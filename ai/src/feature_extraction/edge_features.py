"""Independent numerical reference for the existing ESP 36-feature extractor.

The inputs are already preprocessed, nominal-rate ring buffers, NOT dashboard
snapshots. This is not a new HR algorithm and does not fit any parameter.
"""
from __future__ import annotations
import numpy as np

FEATURE_VERSION = 'edge-features-v1'
FEATURE_NAMES = (
    'eda_mean','eda_std','eda_min','eda_max','eda_ptp','eda_slope',
    'eda_tonic_mean','eda_tonic_std','eda_phasic_mean','eda_phasic_max',
    'eda_phasic_std','eda_phasic_auc','eda_scr_count','eda_scr_amp_mean',
    'acc_norm_mean','acc_norm_std','acc_norm_min','acc_norm_max','acc_norm_ptp',
    'acc_norm_energy','acc_motion_intensity','acc_x_mean','acc_x_std',
    'acc_y_mean','acc_y_std','acc_z_mean','acc_z_std',
    'hr_valid_count','hr_valid_ratio','hr_is_valid','hr_mean','hr_std','hr_min',
    'hr_max','hr_ptp','hr_slope',
)
GRAVITY_REFERENCE = 9.7492342
AXIS_REFERENCES = (2.5510299,-0.7888136,1.5876733)


def _vector(value, maximum, name, finite=True):
    value=np.asarray(value,dtype=np.float32).astype(float)
    if value.ndim!=1 or not 1<=len(value)<=maximum:
        raise ValueError(f'{name}: require 1..{maximum} chronological buffer values')
    if finite and not np.isfinite(value).all(): raise ValueError(f'{name}: preprocessing must resolve missing values')
    return value


def extract_features(eda, acceleration, hr, resting_hr=75.0):
    """Mirror C++ float-input formulas; double accumulation is a numerical oracle.

    EDA capacity240 @4Hz, ACC capacity600 @10Hz, HR capacity60 @1Hz.
    Partial buffers are supported only for probes, not a full inference window.
    NaN/infinite/out-of-range HR follows the existing missing-HR behavior.
    """
    y=_vector(eda,240,'EDA')
    a=np.asarray(acceleration,dtype=np.float32).astype(float)
    if a.ndim!=2 or a.shape[1]!=3 or not 1<=len(a)<=600 or not np.isfinite(a).all():
        raise ValueError('ACC: require 1..600 finite vectors after driver/preprocessing')
    raw=_vector(hr,60,'HR',False)
    if not np.isfinite(resting_hr) or not 40<=resting_hr<=200: raise ValueError('Invalid resting HR')
    mean=float(y.mean()); centered=np.arange(len(y))/4.0
    centered-=centered.mean()
    slope=float(centered@y/(centered@centered)) if len(y)>1 else 0.0
    # Match the asymmetric 20-slot C++ range [-10,+9], clamping the edges.
    tonic=np.array([np.mean(y[np.clip(np.arange(i-10,i+10),0,len(y)-1)]) for i in range(len(y))])
    phasic=np.maximum(0.0,y-tonic)
    # Preserve float threshold/plateau decisions; keep double statistics as oracle.
    phasic32=[]
    for i in range(len(y)):
        total=np.float32(0)
        for offset in range(-10,10):
            total=np.float32(total+np.float32(y[min(len(y)-1,max(0,i+offset))]))
        phasic32.append(max(np.float32(0),np.float32(np.float32(y[i])-np.float32(total/np.float32(20)))))
    phasic32=np.asarray(phasic32)
    peaks=[];last_peak=-4
    for i in range(1,len(y)-1):
        if phasic32[i]>=np.float32(.01) and phasic32[i]>phasic32[i-1] and phasic32[i]>=phasic32[i+1] and i-last_peak>=4:
            peaks.append(float(phasic32[i]));last_peak=i
    duration_scale=240/len(y)
    values=[mean,float(y.std()),float(y.min()),float(y.max()),float(np.ptp(y)),slope,
            float(tonic.mean()),float(tonic.std()),float(phasic.mean()),float(phasic.max()),
            float(phasic.std()),float(phasic.sum()/4*duration_scale),len(peaks)*duration_scale,
            float(np.mean(peaks)) if peaks else 0.0]
    # Norm is produced as float on ESP before storing, then recentered to WESAD reference.
    squared=a.astype(np.float32)**2
    norm32=np.sqrt((squared[:,0]+squared[:,1])+squared[:,2])
    norm=norm32.astype(float)
    # The >0.5 decision is discontinuous: reproduce float32 accumulation here,
    # rather than widening tolerance to hide a whole motion-count difference.
    norm_sum=np.float32(0)
    for value in norm32: norm_sum=np.float32(norm_sum+value)
    mean32=np.float32(norm_sum/np.float32(len(norm32)))
    motion_delta=norm32-mean32
    delta=norm-norm.mean(); adjusted=GRAVITY_REFERENCE+delta
    values += [GRAVITY_REFERENCE,float(delta.std()),float(adjusted.min()),float(adjusted.max()),
               float(np.ptp(adjusted)),float(np.mean(adjusted**2)),float(np.mean(np.abs(motion_delta)>np.float32(0.5))),
               AXIS_REFERENCES[0],float(a[:,0].std()),AXIS_REFERENCES[1],float(a[:,1].std()),
               AXIS_REFERENCES[2],float(a[:,2].std())]
    valid=np.isfinite(raw)&(raw>=40)&(raw<=200)
    ratio=float(valid.mean())
    if not valid.any():
        values += [0.0,0.0,0.0,resting_hr,0.0,resting_hr,resting_hr,0.0,0.0]
    else:
        imputed=raw.copy(); weights=np.where(valid,1.0,0.25)
        last=np.nan; stale=0
        for i,v in enumerate(raw):
            if valid[i]: last=v;stale=0
            elif np.isfinite(last) and stale<15: imputed[i]=last;stale+=1
            else: imputed[i]=np.nan
        first=np.flatnonzero(valid)[0]
        imputed[:first]=raw[first]
        imputed[~np.isfinite(imputed)]=raw[valid].mean()
        avg=float(np.average(imputed,weights=weights))
        var=float(np.average((imputed-avg)**2,weights=weights))
        t=np.arange(len(raw),dtype=float); t-=np.average(t,weights=weights)
        denominator=float(np.sum(weights*t*t))
        hr_slope=float(np.sum(weights*t*(imputed-avg))/denominator) if denominator>1e-6 else 0.0
        minimum,maximum=float(raw[valid].min()),float(raw[valid].max())
        values += [ratio*60,ratio,float(ratio>=0.3),avg,float(np.sqrt(var)) if valid.sum()>=2 else 0.0,
                   minimum,maximum,maximum-minimum,hr_slope]
    return dict(zip(FEATURE_NAMES,values,strict=True))


class EdaMapper:
    """4Hz ESP mapping reference. Output is an index, not calibrated conductance.

    Call only when the AI sampler samples EDA. Context is its current policy state;
    the legacy ADC/physical-conductance branches remain separate.
    """
    def __init__(self):
        self.initialized=False; self.fast=self.slow=self.last_adc=0.0; self.last_eda=1.9574
        self.adc_count=self.us_count=0;self.adc_sum=self.us_sum=0.0
        self.adc_base=1800.0;self.us_base=1.9574

    def sample(self,adc,status='VALID',conductance_us=None,in_attention=False,
               impacts=0,latest_hr=None,resting_hr=75.0):
        calm=latest_hr is None or latest_hr<=resting_hr+4.5
        readable=status in {'VALID','CALIBRATING'} and np.isfinite(adc) and 0<adc<4095
        eda=1.9574
        if readable:
            value=float(adc)
            if not self.initialized:
                self.fast=self.slow=self.last_adc=value; self.initialized=True
            else:
                if abs(value-self.last_adc)<6: value=self.last_adc
                else: self.last_adc=value
                self.fast=.25*value+.75*self.fast
                self.slow=.005*value+.995*self.slow
            physical=conductance_us is not None and np.isfinite(conductance_us) and conductance_us>.05
            if physical:
                us=float(np.clip(conductance_us,.2,25))
                if status=='VALID':
                    if self.us_count<20:
                        self.us_count+=1;self.us_sum+=us;self.us_base=self.us_sum/self.us_count
                    elif not in_attention and impacts==0 and calm and abs(us-self.us_base)<=.35*max(.5,self.us_base):
                        self.us_base=.9985*self.us_base+.0015*us
                    eda=float(np.clip(1.9574+(us-self.us_base)/max(.5,self.us_base)*2.5,.2,15))
            else:
                if status=='VALID':
                    if self.adc_count<20:
                        self.adc_count+=1;self.adc_sum+=value;self.adc_base=self.adc_sum/self.adc_count
                    elif not in_attention and impacts==0 and calm and abs(value-self.adc_base)<=.22*max(150,self.adc_base):
                        self.adc_base=.9985*self.adc_base+.0015*value
                base=max(150,self.adc_base if self.adc_count>=20 else self.slow)
                eda=float(np.clip(1.9574+min(2.2,abs(self.fast-base)/base*3.2)+min(1.5,abs(value-self.fast)/base*4),.2,15))
        elif self.initialized: eda=self.last_eda
        self.last_eda=eda
        return eda
