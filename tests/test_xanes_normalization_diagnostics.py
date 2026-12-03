import numpy as np
from transform_pipeline.xanes.normalization_diagnostics import EnergyWindow,_window_indices,_linear_fit_cube

def test_window_indices_include_bounds():
    energy=np.array([270.,271.,272.,273.,274.,275.])
    assert _window_indices(energy,EnergyWindow("test",270,274)).tolist()==[0,1,2,3,4]

def test_linear_fit_recovers_slope_and_intercept():
    energy=np.array([270.,271.,272.,273.]);data=(2*energy[:,None,None]+5)*np.ones((4,2,3))
    slope,intercept,rms=_linear_fit_cube(energy,data,np.arange(4))
    assert np.allclose(slope,2);assert np.allclose(intercept,5);assert np.allclose(rms,0)


def test_selected_normalization_candidate_is_data_supported():
    from transform_pipeline.xanes.normalization_diagnostics import (
        SELECTED_POST_EDGE,
        SELECTED_PRE_EDGE,
    )

    assert SELECTED_PRE_EDGE.name == "pre_270_274"
    assert SELECTED_POST_EDGE.name == "post_305_312"
