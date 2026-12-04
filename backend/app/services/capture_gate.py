"""Durable initial-calibration gate, separate from AI inference/reset cadence."""
import uuid

from app.services.operational_store import read_record, write_record

CAPTURE_POLICY = 'post-initial-calibration-v1'
GATE_NAMESPACE = 'capture_calibration_gate'


def sample_is_eligible(telemetry):
    life = getattr(getattr(telemetry, 'inference', None), 'lifecycle', None)
    if life and life.version == 3:
        # Warmup after an operator reset is allowed only after the durable
        # initial gate has opened. The caller owns that initial gate.
        return life.measurement_state in {'READY', 'WAITING_HR', 'WARMING'}
    if telemetry.prediction.state.value == 'UNCERTAIN':
        return False
    hr = getattr(telemetry.signal_quality, 'hr', None)
    return getattr(hr, 'reason', None) != 'no_contact'


def advance_gate(db, snapshot, telemetry):
    life = getattr(getattr(telemetry, 'inference', None), 'lifecycle', None)
    modern = life is not None and life.version == 3
    scope = [snapshot.boot_id, snapshot.firmware_version, snapshot.model_version,
             getattr(getattr(telemetry, 'inference', None), 'feature_version', None)]
    if not modern:scope.append(snapshot.session_id)  # Legacy packets have only the session clock.
    previous = read_record(db, GATE_NAMESPACE, snapshot.device_id, {})
    gate = dict(previous)
    measurement = life.measurement_id if modern else None
    if modern and gate.get('scope')==scope and gate.get('awaiting_measurement_id')==measurement:
        return gate  # A late pre-reset packet must not reopen calibration, even after ACK.
    if gate.get('scope') != scope:
        gate = {'scope': scope, 'measurement_id': measurement, 'episode_id': uuid.uuid4().hex,
                'initial_complete': False, 'completed_at_boot_ms': None}
    elif modern and gate.get('measurement_id') != measurement:
        gate['measurement_id'] = measurement
        if life.reset_reason != 'OPERATOR':
            gate.update(episode_id=uuid.uuid4().hex, initial_complete=False, completed_at_boot_ms=None)
    if modern and gate.get('awaiting_measurement_id') not in (None,measurement):
        gate.pop('awaiting_measurement_id',None)
    if not modern and gate['initial_complete']:
        no_contact=getattr(getattr(telemetry.signal_quality,'hr',None),'reason',None)=='no_contact'
        if no_contact:gate.setdefault('no_contact_since_ms',snapshot.timestamp_ms)
        else:gate.pop('no_contact_since_ms',None)
        expired=no_contact and snapshot.timestamp_ms-gate['no_contact_since_ms']>=5200
        if telemetry.prediction.state.value=='UNCERTAIN' or expired:
            gate.update(episode_id=uuid.uuid4().hex, initial_complete=False, completed_at_boot_ms=None)
            gate.pop('no_contact_since_ms',None)
    completed = (life.window_seconds >= 60 and life.measurement_state in {'READY', 'WAITING_HR'}) if modern else (
        telemetry.prediction.state.value in {'NORMAL', 'ATTENTION'} and sample_is_eligible(telemetry))
    if completed and not gate['initial_complete'] and not (modern and gate.get('awaiting_measurement_id')==measurement):
        gate.update(initial_complete=True, completed_at_boot_ms=life.observed_at_boot_ms if modern else snapshot.timestamp_ms)
    if gate != previous:
        write_record(db, GATE_NAMESPACE, snapshot.device_id, gate)
    return gate
