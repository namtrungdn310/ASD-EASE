import pytest


def raw_payload():
    return {
        "schema_version": "1.0", "device_id": "SIM-001", "session_id": "SYN-SESSION001",
        "batch_id": 0, "start_timestamp_ms": 0, "data_origin": "SYNTHETIC",
        "ppg": {"sample_rate_hz": 50, "red": [100] * 50, "ir": [200] * 50},
        "imu": {"sample_rate_hz": 50, "ax": [0] * 50, "ay": [0] * 50, "az": [1] * 50, "gx": [0] * 50, "gy": [0] * 50, "gz": [0] * 50},
        "gsr": {"sample_rate_hz": 20, "adc": [1800] * 20}
    }


def test_raw_batch_schema(client, recording):
    response = client.post("/api/v1/raw-batch", json=raw_payload())
    assert response.status_code == 202


def test_mismatched_ppg_arrays_rejected(client):
    data = raw_payload(); data["ppg"]["ir"] = []
    assert client.post("/api/v1/raw-batch", json=data).status_code == 422


@pytest.mark.parametrize('stream,key,value',[
    ('ppg','red',-1),('ppg','ir',262144),('ppg','red',100.5),('ppg','red',True),
    ('imu','ax',2.01),('imu','gx',-250.01),('gsr','adc',4096),
])
def test_raw_values_follow_declared_units_and_ranges(client,stream,key,value):
    data=raw_payload()
    data[stream][key][0]=value
    assert client.post('/api/v1/raw-batch',json=data).status_code==422


def test_raw_sample_rate_is_an_integer_and_null_slots_are_preserved(client,recording):
    data=raw_payload()
    data.update(batch_id=1, start_timestamp_ms=1000)
    data['ppg']['sample_rate_hz']=50.0
    assert client.post('/api/v1/raw-batch',json=data).status_code==422
    data['ppg']['sample_rate_hz']=50
    data['ppg']['red'][0]=data['ppg']['ir'][0]=None
    assert client.post('/api/v1/raw-batch',json=data).status_code==202

