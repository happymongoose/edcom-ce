import axios from 'axios';
export async function getDraft(url) {
  const response=await axios.get(url);
  if(response.headers && response.headers.etag && response.data && typeof response.data==='object') {
    Object.defineProperty(response.data,'_editRevision',{value:response.headers.etag,configurable:true});
  }
  return response.data;
}
export function patchDraft(url,data,revision,draft=false) {
  return revision ? axios.patch(url,data,{headers:{'If-Match':revision,...(draft?{'X-EDCOM-Draft':'true'}:{})}}) : axios.patch(url,data);
}
export function patchReviewedDraft(url,data,revision){
  const receipt=data.last_calc && data.last_calc.review_id;
  return axios.patch(url,data,{headers:{...(revision?{'If-Match':revision}:{}),...(receipt?{'X-EDCOM-Reviewed':'true','X-EDCOM-Audience-Review':receipt}:{})}});
}
