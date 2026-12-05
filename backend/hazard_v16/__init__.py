"""V16 rental-pricing hazard simulator (confirmed rentals only, relist reset, within-property price elasticity).

Quick use:
    from hazard_v16 import load_parameters, PropertyInput, SimulationConfig, simulate_property, build_web_response
    params = load_parameters()
    prop = PropertyInput(city_code=17, point_rent_2023=19641, lower_rent_2023=14586, upper_rent_2023=27974)
    result = simulate_property(prop, params, SimulationConfig.from_mode('web'))   # F0 drawn from the CRQR interval
    print(result.decision['status'], result.decision['preferred_p'])
"""
from .api import (SCHEMA_VERSION, SimulationResult, build_web_response, elasticity_sensitivity, f0_consistency_inputs,
                  load_parameters, property_from_ml_response, recommend_from_ml_response, simulate_property)
from .kernel import MODE_PRESETS, PreparedProperty, PropertyInput, SimulationConfig, candidate_p_grid, simulate_grid
from .parameters import DEFAULT_PARAMETER_DIR, HazardParameters, ParameterContractError

__version__ = '16.3.0'
__all__ = ['SCHEMA_VERSION', 'SimulationResult', 'build_web_response', 'elasticity_sensitivity', 'f0_consistency_inputs',
           'load_parameters', 'property_from_ml_response', 'recommend_from_ml_response', 'simulate_property', 'MODE_PRESETS',
           'PreparedProperty', 'PropertyInput', 'SimulationConfig', 'candidate_p_grid', 'simulate_grid',
           'DEFAULT_PARAMETER_DIR', 'HazardParameters', 'ParameterContractError', '__version__']
