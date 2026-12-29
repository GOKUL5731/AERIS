export type Prices={
  summary:string,stamp:string,note:string,
  offers:{title:string,host:string,price:string,stock:string,url:string}[]
}

export default function PriceResults({data,disabled,send}:{
  data:Prices,disabled:boolean,send:(value:string)=>void
}){
  return <section className="price-results" aria-label="Price comparison">
    <strong>{data.summary}</strong>
    <div>{data.stamp}</div>
    {data.offers.map((offer,i)=><button type="button" key={offer.url} disabled={disabled}
      title={offer.url} onClick={()=>send('Open option '+(i+1))}>
      <span>{i+1}. {offer.host} ↗</span><b>{offer.price}</b>
      <span>{offer.title}</span><span>{offer.stock}</span>
    </button>)}
    <div>{data.note}</div>
    <div className="live-choices"><button type="button" disabled={disabled} onClick={()=>send('Recheck prices')}>Recheck prices</button></div>
  </section>
}
