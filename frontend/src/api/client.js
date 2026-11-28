const base = '/api'
async function request(path, options={}) {
  const res = await fetch(base + path, options)
  const data = await res.json().catch(()=>({detail:'服务器返回了非 JSON 内容'}))
  if (!res.ok) throw new Error(data.detail || `请求失败：${res.status}`)
  return data
}
const json = (body)=>({method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})
export const api = {
  health:()=>request('/health'), courses:()=>request('/courses'), createCourse:(name,description='')=>request('/courses',json({name,description})), updateCourse:(oldName,name,description='')=>request('/courses/'+encodeURIComponent(oldName),{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({name,description})}), deleteCourse:(name)=>request('/courses/'+encodeURIComponent(name),{method:'DELETE'}), modelStatus:()=>request('/model/status'), testModel:()=>request('/model/test',{method:'POST'}), papers:(course)=>request('/papers'+(course?'?course='+encodeURIComponent(course):'')), datasets:()=>request('/datasets'), reports:()=>request('/reports'),
  chat:(message,course,threshold=0.25)=>request('/chat',json({message,course,threshold})),
  streamChat: async (message, course, threshold=0.25, onEvent=()=>{}, history=[], signal) => {
    const res = await fetch(base + '/chat/stream', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({message,course,threshold,history}),signal})
    if (!res.ok) { const data=await res.json().catch(()=>({detail:`请求失败：${res.status}`})); throw new Error(data.detail || `请求失败：${res.status}`) }
    if (!res.body) throw new Error('当前浏览器不支持流式响应')
    const reader=res.body.getReader(), decoder=new TextDecoder('utf-8'); let buffer=''
    try {
      while(true) {
        const {value,done}=await reader.read(); if(done) break
        buffer += decoder.decode(value,{stream:true})
        const frames=buffer.split('\n\n'); buffer=frames.pop() || ''
        for(const frame of frames) {
          const line=frame.split('\n').find(x=>x.startsWith('data:')); if(!line) continue
          let event; try{event=JSON.parse(line.slice(5).trim())}catch{continue}
          onEvent(event)
          if(event.type==='error') throw new Error(event.data || '流式生成失败')
        }
      }
      buffer += decoder.decode()
      if(buffer.trim().startsWith('data:')) { const event=JSON.parse(buffer.trim().slice(5).trim()); onEvent(event); if(event.type==='error') throw new Error(event.data || '流式生成失败') }
    } finally { reader.releaseLock() }
  },
  material:(kind,topic,level,course='通用课程',threshold=0.25)=>request('/study-material',json({kind,topic,level,course,threshold})),
  uploadPaper:(file,course='通用课程')=>{const f=new FormData();f.append('file',file);return request('/papers/upload?course='+encodeURIComponent(course),{method:'POST',body:f})},
  search:(query,course,top_k=8,threshold=0.25,mode='hybrid',rerank=false)=>request('/knowledge/search',json({query,course,top_k,threshold,mode,rerank})),
  evaluate:(course,cases,top_k=5,threshold=0.25)=>request('/knowledge/evaluate',json({course,cases,top_k,threshold})),
  status:(course)=>request('/knowledge/status?course='+encodeURIComponent(course)),
  uploadDataset:(file)=>{const f=new FormData();f.append('file',file);return request('/datasets/upload',{method:'POST',body:f})},
  analyze:(name)=>request(`/datasets/${encodeURIComponent(name)}/analyze`),
  saveReport:(title,content)=>request('/reports',json({title,content})), studentDashboard:(course)=>request('/student/dashboard?student_id=demo-student&course='+encodeURIComponent(course)), addActivity:(data)=>request('/student/activities',json(data)), addGoal:(data)=>request('/student/goals',json(data)), completeGoal:(id)=>request(`/student/goals/${id}/complete?student_id=demo-student`,{method:'PATCH'})
}
