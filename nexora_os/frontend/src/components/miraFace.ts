import {Group, MathUtils, Mesh, MeshStandardMaterial, Object3D, Vector3} from 'three'

// The sculpt is in the VRM's rest coordinates. Keep the existing neck and body animation.
export function mountPortrait(head:Object3D, portrait:Group) {
  if (portrait.parent!==head) {
    portrait.position.copy(head.worldToLocal(new Vector3()))
    portrait.traverse(node=>{
      if(!(node instanceof Mesh))return
      node.geometry.userData.fitted=true
      // Preserve the sculpt's painted midtones under the desktop's overhead light.
      if(node.name==='Complexion'&&node.material instanceof MeshStandardMaterial){
        node.material.onBeforeCompile=shader=>{
          shader.fragmentShader=shader.fragmentShader.replace('#include <opaque_fragment>',
            'outgoingLight=mix(outgoingLight,diffuseColor.rgb,.35);\n#include <opaque_fragment>')
        }
      }
    })
    head.add(portrait)
  }
  const eyes=portrait.getObjectByName('Eyes') as Mesh
  const mouth=portrait.getObjectByName('Expression') as Mesh
  const set=(mesh:Mesh,key:string,value:number)=>{
    mesh.morphTargetInfluences![mesh.morphTargetDictionary![key]]=MathUtils.clamp(value,-1,1)
  }
  return (blink:number,x:number,y:number,voice:number,joy:number,concern:boolean,focus:boolean,_t:number,_walk=0,round=0)=>{
    set(eyes,'blink',blink)
    set(eyes,'lookX',x*(1-blink))
    set(eyes,'lookY',y*(1-blink))
    set(mouth,'speak',voice)
    set(mouth,'round',round)
    set(mouth,'joy',joy)
    set(mouth,'concern',concern?1:0)
    set(mouth,'focus',focus?.8:0)
  }
}