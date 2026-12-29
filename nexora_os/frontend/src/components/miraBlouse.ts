import {BufferGeometry, DoubleSide, Float32BufferAttribute, Group, Mesh, MeshStandardMaterial, Object3D, SphereGeometry, Vector3} from 'three'

export function blouseDetails(spine:Object3D){
  if(spine.getObjectByName('Mira tailoring'))return
  const group=new Group()
  group.name='Mira tailoring'
  group.position.copy(spine.worldToLocal(new Vector3()))
  const cotton=new MeshStandardMaterial({color:'#faf9ff',side:DoubleSide,roughness:.82})
  const shell=new MeshStandardMaterial({color:'#fffaff',roughness:.32})
  for(const s of [-1,1]){
    const g=new BufferGeometry()
    const points=[[.045,1.344,.012],[.078,1.317,-.005],[.033,1.285,.074],
      [.094,1.286,.061],[.023,1.247,.105],[.098,1.216,.125],[.057,1.259,.101]]
    g.setAttribute('position',new Float32BufferAttribute(points.flatMap(([x,y,z])=>[x*s,y,z]),3))
    g.setIndex([0,1,2,2,1,3,2,3,6,2,6,4,6,3,5])
    g.computeVertexNormals()
    group.add(new Mesh(g,cotton))
  }
  for(const [y,z] of [[1.164,.133],[1.094,.132],[1.024,.13]]){
    const button=new Mesh(new SphereGeometry(.008,20,12),shell)
    button.position.set(0,y,z)
    button.scale.z=.45
    group.add(button)
  }
  group.children.forEach(child=>{if(child instanceof Mesh)child.geometry.userData.fitted=true})
  spine.add(group)
}

export function dressMira(mesh:Mesh){
  const mat=new MeshStandardMaterial({roughness:.79,side:DoubleSide})
  mat.name='Mira tailored cotton'
  mat.customProgramCacheKey=()=>mat.name
  mat.onBeforeCompile=shader=>{
    shader.vertexShader='varying vec3 seam;\n'+shader.vertexShader.replace('#include <begin_vertex>','#include <begin_vertex>\nseam=position;')
    shader.fragmentShader='varying vec3 seam;\n'+shader.fragmentShader.replace('#include <color_fragment>',`
      float x=abs(seam.x),y=seam.y,z=seam.z;
      vec3 c=vec3(.86,.86,.91);
      if(x>.35)c=vec3(.69,.7,.77);
      if(z>0.){
        if(x<.013)c*=.94;
        if(abs(x-.013)<.0012)c*=.78;
        if(y-1.54*x>1.202)c=vec3(.86,.47,.332);
      }
      if(y<.987){
        c=vec3(.035,.029,.045);
        if(abs(y-.95)<.018){
          c=vec3(.24,.083,.037);
          if(z>0. && x<.032 && (x>.027||abs(y-.95)>.013))c=vec3(.87,.58,.32);
        }
      }
      diffuseColor.rgb=c;
    `)
  }
  mesh.material=mat
  mesh.geometry.clearGroups()
}