import {dressMira} from './miraBlouse'
import {dressKai} from './kaiStreetwear'
import {MToonMaterial} from '@pixiv/three-vrm'
import {DoubleSide,Color,Mesh,MathUtils} from 'three'

// Both variants use the original VRM skeleton and expression clips. Fit once
// in bind space so changing companions never stretches an outfit twice.
export function fitCompanion(mesh:Mesh, kai:boolean){
  if(mesh.geometry.userData.fitted)return
  const material=Array.isArray(mesh.material)?mesh.material[0]:mesh.material
  const name=material.name
  for(const layer of Array.isArray(mesh.material)?mesh.material:[material]){
    if(!(layer instanceof MToonMaterial))continue
    // Soften the cel-shading transition, especially around cheeks and nose.
    if(name.endsWith('_SKIN')||name.endsWith('_HAIR')||name.endsWith('_CLOTH')){
      layer.shadingToonyFactor=.41
      layer.giEqualizationFactor=.56
      layer.parametricRimColorFactor.set(name.endsWith('_HAIR')?'#403852':'#28202b')
      layer.parametricRimFresnelPowerFactor=3.8
      layer.outlineWidthFactor=.00053
    }
  }
  // Preserve texture details and give both the lit and shaded skin a warm undertone.
  if(name==='Body_00_SKIN'||name==='Face_00_SKIN'){
    for(const layer of Array.isArray(mesh.material)?mesh.material:[material]){
      if(layer instanceof MToonMaterial){
        layer.color.set(kai?'#f6c5ac':'#f3bba1')
        layer.shadeColorFactor.set(kai?'#d6947e':'#cb8e7a')
      }
    }
  }
  const shorts=name.includes('Bottoms_01')
  if(material instanceof MToonMaterial&&name.includes('FaceMouth'))material.color.set(kai?'#36201e':'#953d3e')
  if(material instanceof MToonMaterial&&name==='Face_00_SKIN'){
    const original=material.onBeforeCompile.bind(material)
    material.customProgramCacheKey=()=>kai?'Kai complexion':'Mira complexion'
    material.onBeforeCompile=(shader,renderer)=>{
      original(shader,renderer)
      shader.vertexShader='varying vec3 portraitPos;\n'+shader.vertexShader.replace('void main() {','void main() { portraitPos=position;')
      shader.fragmentShader='varying vec3 portraitPos;\n'+shader.fragmentShader.replace(/gl_FragColor = vec4\( col, diffuseColor\.a \);/g,`
        if(portraitPos.z>.025){
          vec2 p=vec2(abs(portraitPos.x),portraitPos.y);
          vec2 cheek=(p-vec2(.052,1.417))/vec2(.026,.016);
          vec2 lips=(p-vec2(.005,1.387+.004*pow(p.x/.024,2.)))/vec2(.018,${kai?'.002':'.006'});
          float blush=exp(-dot(cheek,cheek));
          col*=1.-vec3(-.055,.44,.31)*blush*${kai?'.18':'1.'};
          col*=1.-vec3(.05,.82,.61)*exp(-dot(lips*lips,lips*lips))*${kai?'0.':'1.'};
        }
        gl_FragColor = vec4(col, diffuseColor.a);
      `)
    }
  }
  if(!shorts&&!kai&&!/Hair_00|Face|Eye|Tops_01/.test(name))return
  if(shorts)material.side=DoubleSide
  const g=mesh.geometry
  const p=g.attributes.position
  if(name.includes('Hair_00')||kai&&shorts){
    mesh.visible=false
    if(shorts)g.userData.outfit='streetwear'
    g.userData.fitted=true
    return
  }
  const ramp=MathUtils.smoothstep
  for(let i=0;i<p.count;i++){
    let x=p.getX(i),y=p.getY(i),z=p.getZ(i)
    if(shorts){
      const cuff=MathUtils.clamp((.87-y)/.16,0,1)
      x*=1+.11*cuff
      z*=1+.1*cuff
      y-=.117*cuff
    }
    if(!kai){
      const a=Math.abs(x)
      if(name.includes('Face_00')){
        x*=1-.075*(1-ramp(y,1.355,1.43))
        y+=.003*(1-ramp(y,1.35,1.402))
      }else if(name.includes('FaceBrow')){
        y=1.477+(y-1.48)*2.48
        z+=.003
      }else if(name.includes('Eye')){
        y=1.443+(y-1.443)*1.18
        z+=.0025
      }else if(name.includes('Tops_01')){
        const arm=ramp(a,.163,.276)*ramp(y,1.122,1.19)
        x+=Math.sign(x)*.093*arm
        y+=(1.267-y)*.38*arm
        z+=(-.022-z)*.28*arm
        const waist=1-ramp(y,.95,1.109)
        x*=1-.032*waist
        z*=1+.024*waist
        const tuck=1-ramp(y,.845,.93)
        x*=1-.22*tuck
        z*=1-.3*tuck
      }
    }
    if(kai){
      if(name.includes('Body_00')||name.includes('Tops_01')){
        if(name.includes('Tops_01')){
          const waist=1-ramp(y,.83,1.13)
          y-=.028*waist
          x*=1+.085*ramp(y,.82,.93)*(1-ramp(y,1.2,1.31))
          z*=1+.1*waist
        }else if(y<.92){
          // Relaxed straight-cut denim with a soft break above the high-top.
          const width=(1-ramp(y,.52,.81))*ramp(y,.085,.172)
          const dx=x-Math.sign(x)*.078
          const dz=z+.038*(1-ramp(y,.37,.52))
          const r=Math.max(.019,Math.hypot(dx,dz))
          const radius=.065+.002*Math.cos(65*y+dx*14)+.002*Math.sin(94*y+dz*23)
          const delta=width*(radius/r-1)
          x+=dx*delta
          z+=dz*delta
          if(y<.156&&y>.061){
            const boot=ramp(y,.061,.105)
            x+=dx*.51*boot
            z+=dz*.37*boot
          }
        }else if(Math.abs(x)>.17&&y>1.18){
          const a=Math.abs(x)
          const fullness=ramp(a,.18,.27)*(1-ramp(a,.452,.513))
          const dy=y-1.274,dz=z+.025
          const radius=.055+.005*Math.sin(64*a+dy*25)+.003*Math.cos(107*a+dz*12)
          const expand=fullness*(radius/Math.max(.012,Math.hypot(dy,dz))-1)
          y+=dy*expand
          z+=dz*expand
        }
        const torso=ramp(y,.89,1.1)*(1-ramp(y,1.28,1.36))
        x*=1+.22*ramp(y,1.28,1.345)*(1-ramp(Math.abs(x),.032,.07))+.065*torso*(1-ramp(Math.abs(x),.17,.42))
        z-=(name.includes('Body_00')?.052:.038)*ramp(y,.995,1.12)*torso*ramp(z,.025,.12)*(1-ramp(Math.abs(x),.11,.18))
      }else if(name.includes('Face_00')){
        const ear=ramp(Math.abs(x),.075,.103)*(1-ramp(y,1.43,1.49))
        x*=1-.165*(1-ramp(y,1.35,1.43))-.10*ear
        y+=(1.414-y)*.22*ear
        y-=.013*(1-ramp(y,1.35,1.42))
      }else if(name.includes('FaceBrow')){
        y=1.456+(y-1.481+7.8*(Math.abs(x)-.042)**2)*1.67+.24*(Math.abs(x)-.025)
        z+=.004
      }else if(name.includes('Eye')){
        y=1.443+(y-1.443)*.74+.19*(Math.abs(x)-.042)
        z+=.003
      }
    }
    if((name.includes('Face_00')||name.includes('FaceMouth'))&&z>.025){
      const lip=(1-ramp(Math.abs(y-1.385),.005,.021))*(1-ramp(Math.abs(x),.018,.04))
      y+=lip*((kai?-.81:-.51)*(y-1.387)+(kai?-.0006:.006)*ramp(Math.abs(x),.003,.021))
      x*=1+(kai?.26:.43)*lip
    }
    if(kai&&name.includes('Shoes_01')){
      x+=(x-Math.sign(x)*.077)*.15
      z*=1.06
    }
    if(kai&&y>1.35)x*=.9
    p.setXYZ(i,x,y,z)
  }
  if(kai&&/Hair|Brow/.test(name)){
    const pigment=material as typeof material & {color:Color,shadeColorFactor?:Color}
    pigment.color.set('#14121c')
    pigment.shadeColorFactor?.set('#171f39')
  }
  if(kai)dressKai(mesh,name)
  else if(name.includes('Tops_01'))dressMira(mesh)
  p.needsUpdate=true
  g.computeVertexNormals()
  g.computeBoundingBox()
  g.computeBoundingSphere()
  g.userData.fitted=true
  if(shorts)g.userData.outfit='long-shorts'
}
