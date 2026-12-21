import {LocalRoom} from "@/components/inspiration/LocalRoom";

export const metadata={title:"我的录唱 · 声律工坊",robots:{index:false,follow:false}};

export default function FinishPage(){
  return <main id="main-content" className="listening-room"><LocalRoom/></main>;
}
