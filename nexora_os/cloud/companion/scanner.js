import jsQR from 'jsqr'

export function read(video, buffer) {
  const width=video.videoWidth, height=video.videoHeight
  if(video.readyState<2||!width||!height)return null
  const side=Math.min(width,height)
  const size=Math.min(720,side)
  if(buffer.width!==size)buffer.width=buffer.height=size
  const ctx=buffer.getContext('2d',{willReadFrequently:true})
  ctx.drawImage(video,(width-side)/2,(height-side)/2,side,side,0,0,size,size)
  const pixels=ctx.getImageData(0,0,size,size)
  return jsQR(pixels.data,size,size,{inversionAttempts:'dontInvert'})?.data||null
}
