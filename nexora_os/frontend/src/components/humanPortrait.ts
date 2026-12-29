import {Group, MathUtils, Mesh, MeshStandardMaterial, Object3D, Vector3} from 'three'

export function mountHuman(head:Object3D, portrait:Group) {
  const mesh=portrait.children[0] as Mesh
  if(portrait.parent!==head){
    portrait.position.copy(head.worldToLocal(new Vector3()))
    mesh.geometry.userData.fitted=true
    const material=mesh.material as MeshStandardMaterial
    material.onBeforeCompile=shader=>{
      shader.fragmentShader=shader.fragmentShader.replace('#include <opaque_fragment>',
        'outgoingLight=mix(outgoingLight,diffuseColor.rgb,.72);\n#include <opaque_fragment>')
    }
    head.add(portrait)
  }
  const set=(key:string,value:number)=>{
    mesh.morphTargetInfluences![mesh.morphTargetDictionary![key]]=MathUtils.clamp(value,-1,1)
  }
  return (blink:number,x:number,y:number,voice:number,joy:number,concern:boolean,focus:boolean,_t:number,_walk=0,round=0)=>{
    set('blink',blink)
    set('lookX',x*(1-blink))
    set('lookY',y*(1-blink))
    set('speak',voice)
    set('round',round)
    set('joy',joy)
    set('concern',Number(concern))
    set('focus',Number(focus))
  }
}
