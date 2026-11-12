import React from 'react';
import {compareLabels} from './alphabeticalOptions';
export function visibleLabel(value) {
  if (typeof value === 'string' || typeof value === 'number') return String(value);
  if (React.isValidElement(value)) return visibleLabel(value.props.children);
  return React.Children.toArray(value).map(visibleLabel).join('');
}
export function alphabeticalOptionChildren(children) {
  const choices=React.Children.toArray(children).map(child=>React.isValidElement(child) && child.type==='optgroup' ?
    React.cloneElement(child,{},alphabeticalOptionChildren(child.props.children)) : child);
  const pinned=child=>!React.isValidElement(child) || child.props.value==='' || child.props['data-order-fixed'];
  const label=child=>String(child.props.label || visibleLabel(child.props.children)).trim();
  const sorted=choices.filter(child=>!pinned(child)).sort((a,b)=>compareLabels(label(a),label(b)));
  let index=0;
  return choices.map(child=>pinned(child)?child:sorted[index++]);
}
export function alphabeticalMenuChildren(children) {
  const result=[],group=[];
  const flush=()=>{result.push(...group.sort((a,b)=>compareLabels(visibleLabel(a.props.children).trim(),visibleLabel(b.props.children).trim())));group.length=0;};
  React.Children.toArray(children).forEach(child=>{
    if(!React.isValidElement(child) || child.props.divider || child.props.header || !visibleLabel(child.props.children).trim()) {
      flush();result.push(child);
    } else group.push(child);
  });
  flush();return result;
}
