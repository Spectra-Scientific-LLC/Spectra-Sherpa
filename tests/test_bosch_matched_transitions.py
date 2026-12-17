import hashlib
import h5py
import numpy as np
import pytest
from spectra_sherpa.app.services.bosch_step_comparison import matched_transition_range,step_preview
from spectra_sherpa.io.registry import builtin_registry
from tests.test_bosch_netcdf import files


def test_transition_selector_matches_direction_and_occurrence_not_global_frame_position():
    labels=['passivation']*2+['transition']*3+['etch']*4+['transition']*2+['passivation']*2+['transition']*4+['etch']*3
    assert matched_transition_range(labels,'passivation','etch',1)==(2,5)
    assert matched_transition_range(labels,'passivation','etch',2)==(13,17)
    assert matched_transition_range(labels,'etch','passivation',1)==(9,11)
    with pytest.raises(ValueError,match='not recorded'):
        matched_transition_range(labels,'passivation','etch',3)


def test_matched_preview_samples_exact_begin_middle_end_and_preserves_source_ids(tmp_path):
    raw=tmp_path/'raw';raw.mkdir();path,_,codes,decoder,times=files(raw)
    with h5py.File(path,'a') as f:
        g=f['Wafer_01'];del g['data'];g['data']=np.tile(codes,(3,1))
        del g['times'];g['times']=times[0]+np.arange(12)*.04
        g['times'].attrs['units']='seconds since 1970-01-01 00:00:00 UTC';g['times'].attrs['calendar']='standard'
    sha=hashlib.sha256(path.read_bytes()).hexdigest()
    labels=np.array(['passivation']*3+['transition']*6+['etch']*3,dtype=object)
    catalog=dict(_file_id=1,source_sha256=sha,process_sha256=sha,_private={'Wafer_01':dict(labels=labels)},wafers=[dict(asset_id='Wafer_01',alignment={})])
    dataset,count=step_preview(path,path,asset_id='Wafer_01',step_id='transition',source_sha256=sha,process_sha256=sha,max_rows=3,retained_catalog=catalog,transition_before='passivation',transition_after='etch',transition_occurrence=1)
    assert count==6
    full=builtin_registry.ingest(path,asset_id='Wafer_01').assets[0].dataset
    np.testing.assert_array_equal(dataset.X,full.X[[3,5,8]])
    assert dataset.sample_axis.sample_table['sample_id']==[full.sample_axis.sample_table['sample_id'][i] for i in [3,5,8]]
    assert [s.split(' · ')[0] for s in dataset.sample_axis.labels]==['Beginning','Middle','End']
    all_data,total=step_preview(path,path,asset_id='Wafer_01',step_id='transition',source_sha256=sha,process_sha256=sha,max_rows=0,retained_catalog=catalog,transition_before='passivation',transition_after='etch',transition_occurrence=1)
    assert total==6
    np.testing.assert_array_equal(all_data.X,full.X[3:9])
