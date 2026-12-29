// Keep audio in this tab until the user finishes the recording.
class AerisCapture extends AudioWorkletProcessor {
  constructor(){
    super()
    this.count=0
    this.buffer=new Float32Array(2048)
  }
  process(inputs){
    const block=inputs[0]?.[0]
    if(block)for(const sample of block){
      this.buffer[this.count++]=sample
      if(this.count===this.buffer.length){
        this.port.postMessage(this.buffer)
        this.count=0
      }
    }
    return true
  }
}
registerProcessor('aeris-capture',AerisCapture)
