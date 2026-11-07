import BroadcastTemplate from './BroadcastTemplate';
jest.mock('../components/LoadSave',()=>options=>options.extend);
it('never snapshots or persists sent content through template back navigation',async()=>{
  const save=jest.fn(),snapshot=jest.fn();
  const page=new BroadcastTemplate({data:{sent_at:'2026-11-07T00:00:00Z'},save});
  page._saveCB=snapshot;
  await page.save();
  expect(snapshot).not.toHaveBeenCalled();
  expect(save).not.toHaveBeenCalled();
});
it('waits for the draft snapshot before persistence and stops on snapshot failure',async()=>{
  const order=[];
  const save=jest.fn(()=>{order.push('save');return Promise.resolve();});
  const page=new BroadcastTemplate({data:{},save});
  page._saveCB=()=>{order.push('snapshot');return Promise.resolve();};
  await page.save();expect(order).toEqual(['snapshot','save']);
  page._saveCB=()=>Promise.reject(new Error('Upload still pending'));
  await expect(page.save()).rejects.toMatchObject({message:'Upload still pending'});
  expect(save.mock.calls.length).toBe(1);
});

it('keeps a draft, pending editor snapshot and navigation untouched when its details are invalid',async()=>{
  const save=jest.fn(),snapshot=jest.fn(),push=jest.fn(),reloadUser=jest.fn();
  const page=new BroadcastTemplate({data:{},save,history:{push},reloadUser});
  page.editorTabs={validate:jest.fn(()=>false)};page._saveCB=snapshot;
  await page.handleSubmit({preventDefault:jest.fn()});
  await page.onLinkClick('/broadcasts');
  await page.saveAndExit();
  await page.sendTest('owned@example.invalid');
  expect(page.editorTabs.validate).toHaveBeenCalledTimes(4);
  expect(snapshot).not.toHaveBeenCalled();
  expect(save).not.toHaveBeenCalled();
  expect(reloadUser).not.toHaveBeenCalled();
  expect(push).not.toHaveBeenCalled();
});
