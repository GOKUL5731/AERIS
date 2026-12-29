import {CatmullRomCurve3, DoubleSide, Group, Mesh, MeshStandardMaterial, Object3D, SphereGeometry, TubeGeometry, Vector3} from 'three'


// Keep garment seams fixed to the rig's bind-space coordinates.
const textiles:Record<string,string>={
  Tops_01_CLOTH:`
    fabric=fleece;
    float hem=y+.018*abs(x);
    fabric*=.92+.08*sin(68.*x+sin(y*22.))*below(y,1.09);
    if(hem<.871)fabric*=.61+.09*sin(x*660.);
    float pocket=x+clamp((y-.916)*.58,0.,.06);
    if(y>.891&&y<1.026&&pocket<.129&&z>.04){
      fabric*=1.16;
      fabric*=1.-.55*band(pocket,.12,.127)*above(y,.916);
      fabric*=1.-.4*band(y,1.018,1.026);
    }
    if(z>.015){
      float neckline=y-1.05*x;
      fabric*=1.-.68*band(neckline,1.162,1.182);
      fabric=mix(fabric,vec3(.88,.59,.44),above(neckline,1.182));
    }
  `,
  Body_00_SKIN:`
    if(y<.96){
      float side=abs(x-.079);
      float fold=sin(66.*y+17.*x+1.5*sin(31.*y))*sin(132.*y+35.*x);
      fabric=vec3(.079,.137,.233)*(.9+.075*fold+.21*smoothstep(-.055,.039,z));
      fabric*=1.-.28*band(x,.136,.139);
      fabric*=1.-.32*band(y,.155,.165);
      if(y<.155){
        fabric=vec3(.024,.023,.049);
        fabric=mix(fabric,vec3(.74,.78,.9),band(y,.125,.14));
      }
    }else{
      fabric=fleece*(.89+.13*sin(x*93.+y*34.));
      if(x>.466)fabric*=.54+.09*sin(y*660.);
      if(x>.511||x<.076&&y>1.29)fabric=vec3(.88,.59,.44);
    }
  `,
  Shoes_01_CLOTH:`
    fabric=vec3(.024,.024,.059);
    if(y<.036 || z>.093 || (x>.117&&abs(y-.06-.21*z)<.008))fabric=vec3(.79,.83,.94);
    if(y<.011)fabric=vec3(.12,.13,.21);
    if(z>.013&&z<.089&&y>.056&&abs(x-.077)<.028&&sin(335.*z)>-.15)fabric=vec3(.94);
  `
}
export function dressKai(mesh:Mesh,name:string){
  if(!Object.prototype.hasOwnProperty.call(textiles,name))return
  const mat=new MeshStandardMaterial({roughness:.86,side:DoubleSide})
  mat.name='Kai '+name
  mat.customProgramCacheKey=()=>mat.name
  mat.onBeforeCompile=shader=>{
    shader.vertexShader='varying vec3 seam;\n'+shader.vertexShader.replace('#include <begin_vertex>',
      '#include <begin_vertex>\nseam=position;')
    shader.fragmentShader=`
      varying vec3 seam;
      float above(float d,float a){
        float w=max(.00045,fwidth(d)*.54);
        return smoothstep(a-w,a+w,d);
      }
      float below(float d,float a){return 1.-above(d,a);}
      float band(float d,float a,float b){return above(d,a)*below(d,b);}
    `+shader.fragmentShader.replace('#include <color_fragment>',`
      float x=abs(seam.x), y=seam.y, z=seam.z;
      vec3 fleece=vec3(.024,.024,.034),fabric=fleece;
      ${textiles[name]}
      diffuseColor.rgb=fabric;
    `)
  }
  mesh.material=mat
  mesh.geometry.clearGroups()
}

// A folded hood, cords with metal tips.
export function hoodieDetails(spine:Object3D){
  if(spine.getObjectByName('Kai hood'))return
  const group=new Group()
  group.name='Kai hood'
  group.position.copy(spine.worldToLocal(new Vector3()))
  const fleece=new MeshStandardMaterial({color:'#292932',roughness:.93})
  const dark=new MeshStandardMaterial({color:'#acadb7',roughness:.98})
  const silver=new MeshStandardMaterial({color:'#eef7ff',metalness:.36,roughness:.23,emissive:'#555866'})
  const hood=new Mesh(new SphereGeometry(1,40,24),fleece)
  hood.position.set(0,1.282,-.105)
  hood.scale.set(.158,.125,.09)
  group.add(hood)
  const edge=[[-.094,1.26,.087],[-.14,1.32,.008],[-.122,1.37,-.069]]
  const opening=[ [0,1.174,.114],...edge,[0,1.39,-.131],
    ...edge.slice().reverse().map(([x,y,z])=>[-x,y,z]),[0,1.174,.114] ]
  const rim=new Mesh(new TubeGeometry(new CatmullRomCurve3(opening.map(([x,y,z])=>new Vector3(x,y,z))),72,.018,14),fleece)
  group.add(rim)
  for(const s of [-1,1]){
    const path=new CatmullRomCurve3([new Vector3(s*.059,1.23,.112),new Vector3(s*.058,1.21,.114),
      new Vector3(s*.061,1.12,.126),new Vector3(s*.057,1.018+s*.017,.148)])
    group.add(new Mesh(new TubeGeometry(path,20,.0026,8),dark))
    group.add(new Mesh(new TubeGeometry(new CatmullRomCurve3([path.getPoint(.91),path.getPoint(.955),path.getPoint(1)]),4,.004,8),silver))
  }
  group.children.forEach(child=>{if(child instanceof Mesh)child.geometry.userData.fitted=true})
  spine.add(group)
}
