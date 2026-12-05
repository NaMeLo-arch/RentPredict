"""Portable E2-B1 conditional scenarios. Requires NumPy only; never fits a model."""
from pathlib import Path
import argparse,json
import numpy as np

ROOT=Path(__file__).resolve().parent

def load_city(city_code):
    p=ROOT/'models'/f'city_{int(city_code):02}.json'
    if not p.is_file():raise ValueError(f'City {city_code} unavailable; see city_model_selection.csv')
    return json.loads(p.read_text(encoding='utf-8'))

def covariance_factor(cov):
    a=np.asarray(cov,dtype=float);a=(a+a.T)/2
    v,u=np.linalg.eigh(a)
    if not np.isfinite(a).all() or v.min() < -1e-10:raise ValueError('Invalid covariance')
    return u@np.diag(np.sqrt(np.maximum(v,0)))

def scenario_model(city,scenario):
    matches=[m for m in city['models'].values() if scenario in m['scenarios']]
    if len(matches)!=1:raise ValueError(f'Unknown scenario {scenario}; see scenario_registry.csv')
    return matches[0]

def analytic_forecast(model,horizon):
    """Saved observed-HPI forecast moments; SS variance includes R, not latent-only PI."""
    h=np.arange(1,horizon+1,dtype=float);e=model['engine'];s=model['simulation']
    if e=='Trend_mean':
        mean=s['const']+s['slope']*(s['origin_calendar_t']+h)
        return mean,None,np.exp(mean)*s['duan_smearing']
    if e=='GBM':
        mean=s['origin_log_hpi']+s['d']*h;var=s['sigma']**2*h
    elif e=='SS_M2':
        mean=s['filtered_market_log_mean']+s['d']*h
        var=s['filtered_variance']+s['q']*h+s['R']
    elif e=='Gaussian_state_space':
        a=np.array(s['initial_predicted_mean'],float);P=np.array(s['initial_predicted_covariance'],float)
        Z=np.array(s['design'],float);T=np.array(s['transition'],float);G=np.array(s['selection'],float)
        Q=np.array(s['state_covariance'],float);H=np.array(s['observation_covariance'],float)
        D=np.array(s['future_observation_intercepts'],float);C=np.array(s['future_state_intercepts'],float)
        means=[];variances=[]
        for j in range(horizon):
            means.append(float(D[j]+(Z@a)[0]));variances.append(float((Z@P@Z.T+H)[0,0]))
            a=C[j]+T@a;P=T@P@T.T+G@Q@G.T
        mean=np.array(means);var=np.array(variances)
    else:raise ValueError(f'Unsupported engine {e}')
    if not np.isfinite(var).all() or np.min(var)<-1e-10:raise ValueError('Invalid forecast variance')
    var=np.maximum(var,0)
    return mean,var,np.exp(mean+var/2)

def draw_trend_residual_factors(model,scenario,rng,n_paths,horizon):
    """Draw calendar-valid empirical blocks, with arithmetic-mean preservation."""
    lengths={'Trend_residual_iid':1,'Trend_residual_blocks_3':3,'Trend_residual_blocks_6':6}
    if scenario not in lengths:raise ValueError('Unknown Trend sampling scenario')
    length=lengths[scenario];r=model['historical_residuals'];b=r['blocks'][str(length)]
    blocks=np.array(b['calendar_indices'],dtype=np.int16)
    if not len(blocks):raise ValueError('No supported residual blocks; never fill a missing source month')
    source=rng.integers(len(blocks),size=(n_paths,(horizon+length-1)//length))
    indices=blocks[source].reshape(n_paths,-1)[:,:horizon]
    e=np.array(r['centered_calendar_residuals'],dtype=float)[indices]
    normalizers=np.array(b['mean_exp_by_phase'],dtype=float)[np.arange(horizon)%length]
    factors=np.exp(e)/normalizers[None,:]
    if not np.isfinite(factors).all():raise ValueError('Invalid sampled residual factors')
    return factors,indices

def analytic_trend_residual_moments(model,scenario,horizon):
    """Exact finite-pool means and covariance of growth multipliers, including h0."""
    length={'Trend_residual_iid':1,'Trend_residual_blocks_3':3,'Trend_residual_blocks_6':6}[scenario]
    r=model['historical_residuals'];b=r['blocks'][str(length)]
    e=np.array(r['centered_calendar_residuals'],dtype=float)[np.array(b['calendar_indices'],dtype=int)]
    factors=np.exp(e)/np.array(b['mean_exp_by_phase'])[None,:]
    mean=np.exp(model['simulation']['slope']*np.arange(horizon+1));cov=np.zeros((horizon+1,horizon+1))
    for i in range(1,horizon+1):
        for j in range(i,horizon+1):
            if (i-1)//length==(j-1)//length:
                z=np.mean(factors[:,(i-1)%length]*factors[:,(j-1)%length])-1
                cov[i,j]=cov[j,i]=mean[i]*mean[j]*z
    return mean,cov

def simulate_primary(city_code,*,trend_sampling='iid',**kwargs):
    """Working stochastic pricing entry, preserving the registered primary specification."""
    c=load_city(city_code);m=c['primary_model']
    if m=='Trend':
        mapping={'iid':'Trend_residual_iid','blocks3':'Trend_residual_blocks_3','blocks6':'Trend_residual_blocks_6'}
        if trend_sampling not in mapping:raise ValueError('trend_sampling must be iid, blocks3, or blocks6')
        scenario=mapping[trend_sampling]
    elif m=='State-Space':scenario='SS_latent'
    else:scenario=m.replace('+','_plus_')+'_observed_proxy'
    r=simulate_paths(city_code,scenario,**kwargs)
    r['metadata']['Entry']='Registered_Primary_With_Conditional_Stochastic_Extension'
    return r

def simulate_paths(city_code,scenario,*,horizon=12,n_paths=5000,seed=42,starting_rent=15000.):
    """Preserve row identity across months. Horizon is calendar months after 2023-12."""
    if not isinstance(horizon,int) or not 1<=horizon<=33:raise ValueError('horizon must be 1..33; saved protocol origin is 2023-12')
    if not isinstance(n_paths,int) or n_paths<1:raise ValueError('n_paths must be a positive integer')
    if not np.isfinite(starting_rent) or starting_rent<=0:raise ValueError('starting_rent must be positive and finite')
    if scenario=='primary':return simulate_primary(city_code,horizon=horizon,n_paths=n_paths,seed=seed,starting_rent=starting_rent)
    city=load_city(city_code);model=scenario_model(city,scenario);s=model['simulation'];engine=model['engine']
    residual_indices=None
    rng=np.random.default_rng(seed);h=np.arange(horizon+1,dtype=float)
    if engine=='Trend_mean':
        log=(s['const']+s['slope']*(s['origin_calendar_t']+h))[None,:]
        mean_hpi=np.exp(log)*s['duan_smearing']
        if scenario=='Trend_mean':hpi=mean_hpi
        else:
            factors,residual_indices=draw_trend_residual_factors(model,scenario,rng,n_paths,horizon)
            hpi=mean_hpi*np.column_stack([np.ones(n_paths),factors])
    elif engine=='GBM':
        z=rng.normal(size=(n_paths,horizon))
        log=np.column_stack([np.full(n_paths,s['origin_log_hpi']),s['origin_log_hpi']+np.cumsum(s['d']+s['sigma']*z,axis=1)])
        hpi=np.exp(log)
    elif engine=='SS_M2':
        x0=s['filtered_market_log_mean']+np.sqrt(s['filtered_variance'])*rng.normal(size=n_paths)
        latent=np.column_stack([x0,x0[:,None]+np.cumsum(s['d']+np.sqrt(s['q'])*rng.normal(size=(n_paths,horizon)),axis=1)])
        if scenario=='SS_latent':log=latent
        elif scenario=='SS_observed':log=np.column_stack([np.full(n_paths,s['origin_log_hpi']),latent[:,1:]+np.sqrt(s['R'])*rng.normal(size=(n_paths,horizon))])
        else:raise ValueError('SS scenario mismatch')
        hpi=np.exp(log)
    elif engine=='Gaussian_state_space':
        a0=np.array(s['initial_predicted_mean'],float);P0=covariance_factor(s['initial_predicted_covariance'])
        a=a0[None,:]+rng.normal(size=(n_paths,len(a0)))@P0.T
        Z=np.array(s['design'],float);T=np.array(s['transition'],float);G=np.array(s['selection'],float)
        Q=covariance_factor(s['state_covariance']);H=covariance_factor(s['observation_covariance'])
        D=np.array(s['future_observation_intercepts'],float);C=np.array(s['future_state_intercepts'],float)
        log=np.empty((n_paths,horizon+1));log[:,0]=s['origin_log_hpi']
        for j in range(horizon):
            log[:,j+1]=D[j]+(a@Z.T)[:,0]+(rng.normal(size=(n_paths,H.shape[0]))@H.T)[:,0]
            if j+1<horizon:a=C[j]+a@T.T+(rng.normal(size=(n_paths,Q.shape[0]))@Q.T)@G.T
        hpi=np.exp(log)
    else:raise ValueError(f'Unsupported engine {engine}')
    if not np.isfinite(hpi).all() or np.any(hpi<=0):raise ValueError('Nonpositive or nonfinite paths')
    multipliers=hpi/hpi[:,[0]]
    if not np.all(multipliers[:,0]==1):raise AssertionError('Invalid multiplier anchor')
    role=city['scenario_metadata'][scenario]
    meta={'City_Code':city_code,'City':city['city'],'Model':model['model_id'],'Scenario':scenario,'Version':'E2-B1','Origin':'2023-12','Train_Start':'2018-05','Train_End':'2023-12','Horizon':horizon,'N_Paths':len(hpi),'Seed':seed,'Starting_Rent':starting_rent,'Role':role['Role'],'Target':role['Target'],'Status':role['Status'],'Primary_Model':city['primary_model'],'Applicable_Horizon':city['applicable_horizon'],'Parameter_Uncertainty_Included':False,'Market_Risk_Calibrated':False,'Identification':model['identification'],'Uses_Future_Actual':False,'Date_Origin_May_Be_Relabelled_As_Current_Forecast':False}
    result={'months':np.array(city['months'][:horizon+1],dtype=str),'path_ids':np.arange(len(hpi)),'hpi':hpi,'multipliers':multipliers,'rents':starting_rent*multipliers,'metadata':meta}
    if residual_indices is not None:
        result['residual_source_calendar_indices']=residual_indices
        meta.update(Sampling_Method=role['Sampling_Method'],Block_Length=int(role['Block_Length']),Historical_Residual_N=model['historical_residuals']['n_observed'],Residuals_Cumulated=False,Arithmetic_Mean_Path_Preserved=True,Innovation_Distribution='Finite_Historical_Residual_Distribution',Sampling_Suitability=role['Sampling_Suitability'],Initial_Residual_Conditioned_On=False,Variance_Includes_Observation_Index_Proxy_Noise=True)
    return result

def save_paths(result,path):
    """Refuse overwriting another result. NPZ is readable with allow_pickle=False."""
    p=Path(path);p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('xb') as f:np.savez_compressed(f,**{k:v for k,v in result.items() if k!='metadata'},metadata_json=np.array(json.dumps(result['metadata'],ensure_ascii=False)))

def main():
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--city',type=int,default=8);a.add_argument('--scenario',default='primary');a.add_argument('--trend-sampling',choices=['iid','blocks3','blocks6'],default='iid');a.add_argument('--horizon',type=int,default=12);a.add_argument('--n-paths',type=int,default=5000);a.add_argument('--seed',type=int,default=42);a.add_argument('--starting-rent',type=float,default=15000);a.add_argument('--output')
    x=a.parse_args();kw=dict(horizon=x.horizon,n_paths=x.n_paths,seed=x.seed,starting_rent=x.starting_rent)
    r=simulate_primary(x.city,trend_sampling=x.trend_sampling,**kw) if x.scenario=='primary' else simulate_paths(x.city,x.scenario,**kw)
    print(json.dumps(r['metadata'],ensure_ascii=False,indent=2))
    for h in sorted(set([min(12,x.horizon),x.horizon])):
        growth=np.quantile(r['multipliers'][:,h]-1,[.025,.5,.975])*100
        rent=np.quantile(r['rents'][:,h],[.025,.5,.975])
        print(r['months'][h],'累計成長% P2.5/50/97.5=',growth,'租金 P2.5/50/97.5=',rent)
    if x.output:save_paths(r,x.output);print('Saved',x.output)

if __name__=='__main__':main()
