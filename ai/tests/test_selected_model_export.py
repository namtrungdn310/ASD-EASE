import numpy as np
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from src.models.selected_model_export import parity


def test_real_cpp_logistic_export_keeps_scaler_missing_flags_and_extreme_sigmoid(tmp_path):
    rng=np.random.default_rng(712);X=rng.normal(size=(140,32));X[:,0]*=2000
    X[::5,2]=np.nan;X[::7,10]=np.nan;X[:,31]=np.nan
    y=(np.nan_to_num(X[:,2])+X[:,4]>.2).astype(int)
    pipe=Pipeline([('imputer',SimpleImputer(strategy='median',keep_empty_features=True,add_indicator=True)),
        ('scaler',StandardScaler()),('model',LogisticRegression(C=.3,max_iter=3000))]).fit(X,y)
    bundle={'pipeline':pipe,'threshold':.76,'spec':{'family':'logistic'}}
    probes=rng.normal(size=(100,32));probes[::3,10]=np.nan
    probes=np.vstack((probes,X,np.full((1,32),np.nan),np.full((1,32),1e6),np.full((1,32),-1e6)))
    report=parity(bundle,probes,tmp_path)
    assert report['max_probability_error']<2e-12 and report['class_mismatches']==0
    assert report['scaler_exported'] and report['table_bytes']<2048
    assert report['esp_measured'] is False
