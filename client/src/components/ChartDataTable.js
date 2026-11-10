import React,{Component} from 'react';
export const metricLabel=key=>key==='Delivered'?'Accepted by receiving server':key;
export default class ChartDataTable extends Component{
  state={open:false,page:0};
  componentWillReceiveProps(next){if(next.data!==this.props.data)this.setState({page:0});}
  render(){
    const data=this.props.data || [],series=this.props.series || [],pages=Math.max(1,Math.ceil(data.length/50)),page=Math.min(this.state.page,pages-1);
    return <div className="ed-chart-data"><button type="button" className="btn btn-default" aria-expanded={this.state.open} onClick={()=>this.setState({open:!this.state.open})}>{this.state.open?'Hide data table':'View data table'}</button>
      {this.state.open && <div role="region" aria-label="Chart data table" tabIndex="0" style={{overflowX:'auto',marginTop:12}}><table className="table"><caption>Sending results · counts per interval</caption><thead><tr><th scope="col">Interval</th>{series.map(key=><th key={key} scope="col">{metricLabel(key)}</th>)}</tr></thead><tbody>{data.slice(page*50,(page+1)*50).map((row,index)=><tr key={index}><th scope="row">{row[this.props.labelKey]}</th>{series.map(key=><td key={key}>{typeof row[key]==='number' && Number.isFinite(row[key])?row[key].toLocaleString():'Not available'}</td>)}</tr>)}</tbody></table>{!data.length && <p>No observations in this period. This does not establish healthy delivery.</p>}{pages>1 && <div className="ed-button-row"><button type="button" className="btn btn-default" disabled={!page} onClick={()=>this.setState({page:page-1})}>Previous data page</button><span> Page {page+1} of {pages} </span><button type="button" className="btn btn-default" disabled={page===pages-1} onClick={()=>this.setState({page:page+1})}>Next data page</button></div>}</div>}
    </div>;
  }
}
export function withChartData(Chart){
  return props=>{
    const keys=React.Children.toArray(props.children).filter(child=>child.props && child.props.dataKey).map(child=>child.props.dataKey),labelKey=keys[0],series=keys.slice(1);
    return <section className="ed-chart"><div role="region" aria-label="Sending chart; scroll for more intervals" tabIndex="0" style={{overflowX:'auto',maxWidth:'100%'}}><Chart {...props}/></div><ul className="ed-chart-key" aria-label="Chart series">{series.map(key=><li key={key}>{metricLabel(key)}</li>)}</ul><ChartDataTable data={props.data} labelKey={labelKey} series={series}/><p className="ed-chart-note">Acceptance by the receiving server is separate from inbox placement. Opens are engagement signals with measurement limitations.</p></section>;
  };
}
