import React, {Component} from 'react';
import ReactTable from 'react-table';
import './ReadableTable.css';

export function TableSortHeader({label, column, sort, onSort, disabled}) {
  return <span className="ed-table-sort-heading">
    <span className="ed-table-column-label" title={label}>{label}</span>
    <span className="ed-table-sort-controls">
      {[false,true].map(desc=><button key={String(desc)} type="button"
        aria-label={'Sort by '+label+(desc?' descending':' ascending')}
        title={'Sort '+(desc?'descending':'ascending')}
        aria-pressed={!!sort && sort.id===column && sort.desc===desc}
        disabled={disabled} onClick={event=>{event.stopPropagation();onSort({id:column,desc});}}>
        <span aria-hidden="true">{desc?'↓':'↑'}</span>
      </button>)}
    </span>
  </span>;
}

// Keep the table's own data viewport scrollable; pagination stays outside it.
export default class ReadableTable extends Component {
  state={overflow:false};
  componentDidMount(){
    this.table=this.root.querySelector('.rt-table');
    window.addEventListener('resize',this.measure);
    if(this.table && window.ResizeObserver){this.observer=new window.ResizeObserver(this.measure);this.observer.observe(this.table);}
    this.measure();
  }
  componentDidUpdate(){this.measure();}
  componentWillUnmount(){window.removeEventListener('resize',this.measure);if(this.observer)this.observer.disconnect();}
  measure=()=>{
    if(!this.table)return;
    const overflow=this.table.scrollWidth>this.table.clientWidth;
    if(overflow!==this.state.overflow)this.setState({overflow});
  };
  render(){
    const {label,className,getTableProps,getTheadThProps,columns,...props}=this.props;
    const readableColumns=columns.map(column=>({...column,minWidth:column.minWidth || column.width || 180}));
    return <div className="ed-readable-table-container" ref={element=>{this.root=element;}}>
      {this.state.overflow && <p className="ed-table-scroll-hint">Scroll horizontally for more columns.</p>}
      <ReactTable {...props} columns={readableColumns} className={['ed-readable-table',className].filter(Boolean).join(' ')}
        getTableProps={(...args)=>({...((getTableProps && getTableProps(...args)) || {}),tabIndex:0,'aria-label':label})}
        getTheadThProps={(...args)=>({...(args[2] && typeof args[2].Header==='string'?{title:args[2].Header}:{}),...((getTheadThProps && getTheadThProps(...args)) || {})})} />
    </div>;
  }
}
