import React,{Component} from 'react';
import {scheduleCandidates,wallTimeForInstant} from '../utils/scheduleTime';
export default class ScheduleTime extends Component{
  constructor(props){
    super(props);this.zone=props.zone || Intl.DateTimeFormat().resolvedOptions().timeZone;
    let raw='';try{raw=wallTimeForInstant(props.value || props.fallback,this.zone);}catch(e){}
    const resolved=scheduleCandidates(raw,this.zone);
    this.state={raw,...resolved,choice:props.value || (resolved.choices.length===1?resolved.choices[0].value:'')};
  }
  componentDidMount(){if(!this.props.disabled)this.activate();}
  componentDidUpdate(previous){if(previous.disabled && !this.props.disabled)this.activate();}
  activate=()=>{
    if(this.state.choice && this.state.choices.some(choice=>choice.value===this.state.choice)){
      this.props.onChange(this.state.choice);this.props.onValidity(true);
    }else this.resolve(this.state.raw);
  };
  componentWillReceiveProps(next){
    if(next.value && next.value!==this.props.value && next.value!==this.state.choice){
      try{const raw=wallTimeForInstant(next.value,this.zone);this.setState({raw,...scheduleCandidates(raw,this.zone),choice:next.value});}catch(e){}
    }
  }
  resolve=raw=>{
    const result=scheduleCandidates(raw,this.zone),choice=result.choices.length===1?result.choices[0].value:'';
    this.setState({raw,...result,choice});this.props.onChange(choice || null);this.props.onValidity(!!choice);
  };
  choose=value=>{this.setState({choice:value});this.props.onChange(value);this.props.onValidity(true);};
  render(){
    return <div className="ed-schedule-time"><label htmlFor="schedule-local-time">Send date and time<input id="schedule-local-time" type="datetime-local" className="form-control" value={this.state.raw} disabled={this.props.disabled} onChange={event=>this.resolve(event.target.value)} aria-describedby="schedule-timezone schedule-time-error" aria-invalid={!!this.state.error || (!this.state.choice && !this.props.disabled)}/></label><p id="schedule-timezone">Timezone: <strong>{this.zone}</strong></p>{this.state.error && !this.props.disabled && <p id="schedule-time-error" role="alert">{this.state.error}</p>}{this.state.choices.length>1 && !this.props.disabled && <fieldset><legend>This time occurs twice. Choose an occurrence.</legend>{this.state.choices.map((choice,index)=><label key={choice.value} style={{display:'block'}}><input type="radio" name="schedule-occurrence" checked={this.state.choice===choice.value} onChange={()=>this.choose(choice.value)}/> {index===0?'First':'Second'} occurrence ({choice.label})</label>)}</fieldset>}</div>;
  }
}
