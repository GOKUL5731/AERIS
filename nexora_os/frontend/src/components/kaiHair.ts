import {BufferGeometry, CatmullRomCurve3, Color, DoubleSide, Float32BufferAttribute, Mesh, MeshStandardMaterial, Object3D, Vector3} from 'three'

// Coordinates in millimetres in the character's bind pose. Loft the locks
// into one mesh so the new haircut costs a single draw call.
type Point=[number,number,number]
export function sweptHair(head:Object3D,mira=false){
  const style=mira?'Mira waves':'Kai sweep'
  if(head.getObjectByName(style))return
  const positions:number[]=[], colors:number[]=[], indices:number[]=[]
  const origin=new Vector3(0,1.48,-.025)
  const point=(p:Point)=>new Vector3(p[0],p[1]+1480,p[2]).multiplyScalar(.001)
  function strand(points:Point[],width:number,depth:number,tone:string){
    const path=new CatmullRomCurve3(points.map(point))
    const start=positions.length/3
    const steps=mira?36:22, sides=mira?14:9
    const tint=new Color(tone)
    for(let j=0;j<=steps;j++){
      const t=j/steps, center=path.getPoint(t), tangent=path.getTangent(t)
      const across=center.clone().sub(origin).cross(tangent).normalize()
      const outward=tangent.clone().cross(across).normalize()
      const scale=.001*Math.max(.006,Math.pow(Math.sin(Math.PI*Math.pow(t,1.01)),mira?.39:1.03))
      for(let i=0;i<sides;i++){
        const a=2*Math.PI*i/sides
        const vertex=center.clone().addScaledVector(across,width*scale*Math.cos(a)*(mira?1:1.06))
          .addScaledVector(outward,depth*scale*Math.sin(a)*(mira?1:.75))
        positions.push(...vertex.toArray())
        const c=tint.clone().multiplyScalar(.41+.46*Math.sin(t*Math.PI)+.17*Math.sin(a))
        colors.push(...c.toArray())
        if(j){
          const k=start+j*sides+i,l=start+j*sides+(i+1)%sides
          indices.push(k-sides,l-sides,k,k,l-sides,l)
        }
      }
    }
  }
  if(mira){
    const shades=['#603930','#754635','#86513e','#734232','#905b45']
    // Center part and shoulder-length S curls, layered around the back of the head.
    for(const s of [-1,1]){
      for(let i=0;i<12;i++){
        const theta=i*.145, c=Math.cos(theta),d=Math.sin(theta)
        const tip=-174+9*Math.cos(i*1.65)
        strand([[0,111,36],[s*48*c,124,-19-74*d],[s*95*c,78,-20-106*d],
          [s*110*c,-7,-20-128*d],[s*95*c,-82,-21-109*d],
          [s*109*c,tip+11,-20-124*d],[s*147*c,tip+31,-19-127*d]],
          24,19,shades[i%4])
      }
      for(let i=0;i<6;i++){
        const dx=i*4
        strand([[0,104-i*3,49],[s*42,118-i*5,50+i*4],[s*(89-dx),71,35+i*5],
          [s*(112-dx),-12,9+i*8],[s*(103-dx),-86,5+i*6],
          [s*(119-dx),-151-i*4,16+i*6],[s*(152-dx),-132-i*7,18+i*5]],
          14,12,shades[(i+2)%5])
      }
      for(let i=0;i<5;i++){
        strand([[0,86-i*3,62],[s*30,108-i*6,76+i*3],[s*65,87-i*6,66+i*3],
          [s*93,39-i*6,46+i*5],[s*(115+i*3),16-i*5,31+i*4]],
          12,9,shades[(i+1)%5])
      }
    }
  }else{
  // Layered crown, lifted tips and a broken central fringe.
  const ink='#0d0e17',slate='#222331',blue='#161720'
  for(const s of [-1,1]){
    // Short undercut, with longer locks breaking the silhouette.
    for(let i=0;i<6;i++){
      const z=42-i*25
      const k=1-.045*i
      strand([[9*s,117,z*.48],[53*s,106,z],[83*s,75*k,z-4],[96*s,30*k,z-11],[s*(122-i*3),16-i*6,z-32]],26,18,i%2?blue:ink)
      strand([[s*25,87,z*.42],[s*68,66,z],[s*91,26,z-5],[s*96,1,z-24],[s*(124-i*4),-24-i*7,z-36]],22,13,ink)
    }
    for(let i=0;i<5;i++){
      const z=45-i*31
      strand([[5*s,82,z*.46],[s*26,120,z-5],[s*76,106+9*Math.sin(i),z-14],
        [s*104,86+i*4,z-33],[s*(143-i*4),98+i*5,z-44]],24,16,i===0?slate:blue)
    }
    strand([[s*12,116,0],[s*52,128,-26],[s*85,138,-54],[s*112,168,-72]],20,13,blue)
    strand([[s*36,91,31],[s*72,70,45],[s*105,54,29],[s*140,61,6]],17,11,slate)
    strand([[s*41,67,53],[s*74,35,56],[s*78,-5,53],[s*86,-49,22]],17,10,ink)
    strand([[s*21,86,55],[s*48,59,74],[s*67,18,67],[s*76,-25,54]],19,10,blue)
    strand([[s*8,90,48],[s*23,62,81],[s*37,28,90],[s*59,-6,75]],20,10,slate)
    strand([[s*19,88,52],[s*24,59,84],[s*27,8,87],[s*39,-20,83]],12,7,ink)
    strand([[s*31,82,41],[s*60,64,66],[s*87,38,55],[s*117,32,25]],15,9,blue)
    strand([[s*69,31,28],[s*79,-4,39],[s*94,-28,10],[s*114,-42,-20]],14,8,ink)
  }
  for(let i=-3;i<=3;i++){
    const x=i*21
    strand([[x*.7,83,11],[x,126,-22],[x-12,112,-88],[x,55,-132],[x,5,-131]],22,15,ink)
  }
  strand([[31,110,-61],[11,136,-35],[-25,145,-21],[-62,144,-12],[-99,171,-13]],20,13,blue)
  strand([[30,112,10],[19,135,4],[-10,149,-9],[-46,190,-37]],16,13,slate)
  strand([[13,93,8],[22,132,-10],[40,156,-17],[42,183,-26]],12,9,blue)
  strand([[18,128,-21],[6,129,41],[-18,97,74],[-23,51,88],[-9,4,91]],26,15,blue)
  strand([[-10,117,16],[15,113,69],[11,62,91],[6,9,96],[-8,-39,96]],23,12,ink)
  strand([[18,112,23],[4,97,68],[-3,62,95],[3,3,101],[0,-26,96]],12,8,slate)
  strand([[21,111,6],[39,94,47],[64,74,58],[100,67,45],[132,83,32]],18,10,blue)
  strand([[14,117,26],[-28,118,50],[-78,98,35],[-123,121,24]],16,11,slate)
  }
  const g=new BufferGeometry()
  g.setAttribute('position',new Float32BufferAttribute(positions,3))
  g.setAttribute('color',new Float32BufferAttribute(colors,3))
  g.setIndex(indices)
  g.computeVertexNormals()
  g.userData.fitted=true
  const hair=new Mesh(g,new MeshStandardMaterial({vertexColors:true,side:DoubleSide,roughness:mira?.56:.61}))
  hair.name=style
  hair.position.copy(head.worldToLocal(new Vector3()))
  head.add(hair)
}
