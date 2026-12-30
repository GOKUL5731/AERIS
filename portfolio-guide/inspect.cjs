const lib=process.env.APPDATA+'/npm/node_modules/firebase-tools/lib/'
const site='gokul-portfolio-8a8b'
async function inspect(){
 const options={project:site}
 const auth=require(lib+'auth')
 auth.setActiveAccount(options,auth.getGlobalDefaultAccount())
 await require(lib+'requireAuth').requireAuth(options)
 const channel=await require(lib+'hosting/api').getChannel(site,site,'live')
 const v=channel.release.version
 const client=new (require(lib+'apiv2').Client)({urlPrefix:require(lib+'api').hostingApiOrigin(),apiVersion:'v1beta1',auth:true})
 const {body}=await client.get('/'+v.name+'/files')
 console.log(JSON.stringify({name:v.name,config:v.config,paths:body.files.map(f=>f.path),more:!!body.nextPageToken}))
}
inspect().catch(e=>{console.error(e.message);process.exitCode=1})
