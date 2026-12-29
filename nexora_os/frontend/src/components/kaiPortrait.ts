import {AnimationMixer, AnimationClip, Group, Mesh, MeshStandardMaterial, Object3D, Quaternion, Vector3, Vector4, SkinnedMesh, MathUtils} from 'three'

// Keep the source rig and walk clip intact. Attach a copy of the head surface
// to the full-length skeleton, which has the missing legs and articulated hands.
export function mountKai(head:Object3D, model:Group,walkClip:AnimationClip){
  const source=model.getObjectByName('Mesh_0') as SkinnedMesh
  const mixer=new AnimationMixer(model)
  const walk=mixer.clipAction(walkClip)
  walk.play()
  const neck=model.getObjectByName('mixamorigHead')!
  const base=neck.quaternion.clone()
  const existing=head.getObjectByName('Kai GLB portrait') as Mesh|undefined
  const eyes=new Vector4(),mood=new Vector4()
  const mesh=existing||new Mesh(source.geometry.clone(),(source.material as MeshStandardMaterial).clone())
  if(!existing){
    const g=mesh.geometry
    const p=g.attributes.position
    const index=g.index!
    const keep:number[]=[]
    const skin=g.attributes.skinIndex, weights=g.attributes.skinWeight
    const skull=source.skeleton.bones.map(b=>b.name==='mixamorigHead'||b.name.startsWith('Bone_'))
    function onHead(i:number){
      const y=p.getY(i)
      let influence=0
      for(let j=0;j<4;j++){
        if(skull[skin.getComponent(i,j)])influence+=weights.getComponent(i,j)
      }
      return y>1.143&&influence>.72&&(y>1.335||p.getZ(i)>-.209)

    }
    for(let i=0;i<index.count;i+=3){
      const a=index.getX(i),b=index.getX(i+1),c=index.getX(i+2)
      if(onHead(a)&&onHead(b)&&onHead(c))keep.push(a,b,c)
    }
    g.setIndex(keep)
    g.userData.fitted=true
    mesh.name='Kai GLB portrait'
    mesh.scale.set(.331,.368,.36)
    mesh.position.copy(head.worldToLocal(new Vector3(0,.921,-.004)))
    head.add(mesh)
  }
  const mat=mesh.material as MeshStandardMaterial
  mat.roughness=.71
  mat.customProgramCacheKey=()=>'Kai sculpt 1'
  mat.onBeforeCompile=shader=>{
    shader.uniforms.eyeCue={value:eyes}
    shader.uniforms.moodCue={value:mood}
    shader.vertexShader='varying vec3 rest; uniform vec4 eyeCue;\n'+shader.vertexShader.replace('#include <begin_vertex>',`
      #include <begin_vertex>
      rest=position;
      if(position.z>.1)transformed.y-=.02*eyeCue.w*(1.-smoothstep(1.17,1.25,position.y));
    `)
    shader.fragmentShader=`
      varying vec3 rest;
      uniform vec4 eyeCue;
      uniform vec4 moodCue;
      float softEdge(float d){return 1.-smoothstep(-.002,.002,d);}
    `+shader.fragmentShader.replace('#include <color_fragment>',`
      float x=abs(rest.x), y=rest.y, z=rest.z;
      vec3 hair=vec3(.012,.012,.022);
      vec3 skin=vec3(.95,.647,.484);
      float hairline=1.49-.16*x;
      float fringe=step(1.351,y)*step(.255-.27*x,z);
      float temple=step(.192,x)*step(1.367,y);
      float back=step(z,-.018+.18*x);
      float dark=max(max(step(hairline,y),fringe),max(temple,back));
      if(y<1.34&&x>.175)dark=1.;
      vec3 paint=mix(skin,hair,dark);
      if(dark<.5&&z>.085){
        float u=(x-.105)/.067;
        float v=y-1.389-.14*(x-.105);
        float arc=max(0.,1.-u*u);
        vec3 ink=vec3(.014,.007,.008);
        float openEye=1.-eyeCue.x;
        float top=.028*pow(arc,.64)*openEye;
        float lower=-.019*pow(arc,.68)*openEye;
        if(abs(u)<1.){
          float eye=softEdge(max(v-top,lower-v));
          vec2 delta=vec2(rest.x-sign(rest.x)*.104-eyeCue.y*.012,y-1.392-eyeCue.z*.007);
          float radius=length(delta);
          vec3 iris=mix(vec3(.024,.01,.008),vec3(.27,.087,.028),smoothstep(-.005,.019,-delta.y));
          iris=mix(iris,ink,max(softEdge(radius-.012),softEdge(.021-radius)));
          iris=mix(iris,vec3(1.),softEdge(length(delta-vec2(-.007,.008))-.004));
          paint=mix(paint,mix(vec3(.95,.89,.85),iris,softEdge(radius-.024)),eye);
          paint=mix(paint,ink,softEdge(abs(v-top)-.004*pow(arc,.35)));
          float brow=1.432+.23*(x-.105)+.009*moodCue.y-.009*moodCue.z;
          paint=mix(paint,hair,softEdge(abs(y-brow)-.007*sqrt(arc)));
        }
        float lip=y-1.247-(.004+.013*moodCue.x-.014*moodCue.y)*pow(x/.054,2.);
        float width=.058-.019*moodCue.w;
        float opening=(.0024+.019*eyeCue.w)*max(0.,1.-pow(x/width,2.));
        if(x<width){
          float height=lip/max(.001,opening);
          float talking=smoothstep(.18,.65,eyeCue.w);
          vec3 inside=mix(vec3(.083,.014,.014),vec3(.37,.066,.059),
            talking*(1.-smoothstep(-.73,-.28,height)));
          inside=mix(inside,vec3(.82,.68,.59),talking*smoothstep(.51,.77,height));
          paint=mix(paint,inside,softEdge(abs(lip)-opening));
        }
      }
      diffuseColor.rgb=paint;
    `).replace('#include <opaque_fragment>',`
      // Suppress the baked closed-mouth crease while the jaw opens.
      float lipArea=(1.-smoothstep(.05,.082,abs(rest.x)))*
        (1.-smoothstep(.018,.034,abs(rest.y-1.247)))*step(.1,rest.z);
      outgoingLight=mix(outgoingLight,diffuseColor.rgb,.29+.68*lipArea*eyeCue.w);
      #include <opaque_fragment>
    `)
  }
  mat.needsUpdate=true
  return (blink:number,x:number,y:number,voice:number,joy:number,concern:boolean,focus:boolean,t:number,walking=0,round=0)=>{
    eyes.set(blink,MathUtils.clamp(x,-1,1),MathUtils.clamp(y,-1,1),voice)
    mood.set(joy,+concern,+focus,round)
    if(walking>.01){
      mixer.setTime(t%walkClip.duration)
      mesh.quaternion.copy(base).invert().multiply(neck.quaternion).slerp(identity,1-walking)
    }else mesh.quaternion.identity()
  }
}

const identity=new Quaternion()
