const drawing='http://schemas.openxmlformats.org/drawingml/2006/main';
const colors={dk1:'102F38',lt1:'FFFFFF',dk2:'07574E',lt2:'EDF5F2',accent1:'087563',accent2:'007AA1',accent3:'FF6500',accent4:'C5D96D',accent5:'657C83',accent6:'5078A1',hlink:'00628B',folHlink:'604880'};
const solid=color=>'<a:solidFill><a:schemeClr val="'+color+'"/></a:solidFill>';
const fonts=name=>'<a:latin typeface="'+name+'"/><a:ea typeface=""/><a:cs typeface=""/>';
export const deckTheme='<a:theme xmlns:a="'+drawing+'" name="Corporate Lakehouse"><a:themeElements>'+
  '<a:clrScheme name="Aramco COE">'+Object.entries(colors).map(([key,value])=>'<a:'+key+'><a:srgbClr val="'+value+'"/></a:'+key+'>').join('')+'</a:clrScheme>'+
  '<a:fontScheme name="Corporate Lakehouse"><a:majorFont>'+fonts('Aptos Display')+'</a:majorFont><a:minorFont>'+fonts('Aptos')+'</a:minorFont></a:fontScheme>'+
  '<a:fmtScheme name="Corporate Lakehouse"><a:fillStyleLst>'+solid('phClr').repeat(3)+'</a:fillStyleLst><a:lnStyleLst>'+
  [6350,12700,19050].map(w=>'<a:ln w="'+w+'">'+solid('phClr')+'<a:prstDash val="solid"/></a:ln>').join('')+'</a:lnStyleLst>'+
  '<a:effectStyleLst>'+'<a:effectStyle><a:effectLst/></a:effectStyle>'.repeat(3)+'</a:effectStyleLst><a:bgFillStyleLst>'+solid('phClr').repeat(3)+'</a:bgFillStyleLst></a:fmtScheme>'+
  '</a:themeElements><a:objectDefaults/><a:extraClrSchemeLst/></a:theme>';
