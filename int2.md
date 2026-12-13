
Tenor	2Y	5Y	10Y	30Y	Zero		Lower Bound	Upper Bound
Previous CLS	=XLOOKUP(ROUND((Intraday!$B$9-Intraday!$B$10)*1440,0),IFERROR(ROUND(Raw!$A$3:$A$3000*1440,0),-1),IF(ISNUMBER(Raw!$B$3:$B$3000),Raw!$B$3:$B$3000,NA()),NA(),0)	=XLOOKUP(ROUND((Intraday!$B$9-Intraday!$B$10)*1440,0),IFERROR(ROUND(Raw!$D$3:$D$3000*1440,0),-1),IF(ISNUMBER(Raw!$E$3:$E$3000),Raw!$E$3:$E$3000,NA()),NA(),0)	=XLOOKUP(ROUND((Intraday!$B$9-Intraday!$B$10)*1440,0),IFERROR(ROUND(Raw!$G$3:$G$3000*1440,0),-1),IF(ISNUMBER(Raw!$H$3:$H$3000),Raw!$H$3:$H$3000,NA()),NA(),0)	=XLOOKUP(ROUND((Intraday!$B$9-Intraday!$B$10)*1440,0),IFERROR(ROUND(Raw!$J$3:$J$3000*1440,0),-1),IF(ISNUMBER(Raw!$K$3:$K$3000),Raw!$K$3:$K$3000,NA()),NA(),0)			=IFERROR(MIN(-1,FLOOR.MATH(AGGREGATE(15,6,B5:E300,1),1)),-1)	=IFERROR(MAX(1,CEILING.MATH(AGGREGATE(14,6,B5:E300,1),1)),1)
											
Time (JST)	2Y	5Y	10Y	30Y	Zero		LDN Time	LDN Y		NY Time	NY Y
=SEQUENCE(1+ROUND((Intraday!$B$8-Intraday!$B$7)*288,0),1,Intraday!$B$7,1/288)	=(XLOOKUP(ROUND(($A$5#-Intraday!$B$10)*1440,0),IFERROR(ROUND(Raw!$A$3:$A$3000*1440,0),-1),IF(ISNUMBER(Raw!$B$3:$B$3000),Raw!$B$3:$B$3000,NA()),NA(),0)-B$2)*100	=(XLOOKUP(ROUND(($A$5#-Intraday!$B$10)*1440,0),IFERROR(ROUND(Raw!$D$3:$D$3000*1440,0),-1),IF(ISNUMBER(Raw!$E$3:$E$3000),Raw!$E$3:$E$3000,NA()),NA(),0)-C$2)*100	=(XLOOKUP(ROUND(($A$5#-Intraday!$B$10)*1440,0),IFERROR(ROUND(Raw!$G$3:$G$3000*1440,0),-1),IF(ISNUMBER(Raw!$H$3:$H$3000),Raw!$H$3:$H$3000,NA()),NA(),0)-D$2)*100	=(XLOOKUP(ROUND(($A$5#-Intraday!$B$10)*1440,0),IFERROR(ROUND(Raw!$J$3:$J$3000*1440,0),-1),IF(ISNUMBER(Raw!$K$3:$K$3000),Raw!$K$3:$K$3000,NA()),NA(),0)-E$2)*100	=IF(ISNUMBER(A5#),0,NA())		=Intraday!$B$12	=$H$2		=Intraday!$B$13	=$H$2
							=Intraday!$B$12	=$I$2		=Intraday!$B$13	=$I$2
											
											
							Latest 2Y	Latest 5Y	Latest 10Y	Latest 30Y
							=IFERROR(LOOKUP(2,1/ISNUMBER(B5#),B5#),NA())	=IFERROR(LOOKUP(2,1/ISNUMBER(C5#),C5#),NA())	=IFERROR(LOOKUP(2,1/ISNUMBER(D5#),D5#),NA())	=IFERROR(LOOKUP(2,1/ISNUMBER(E5#),E5#),NA())
											
											
											
											
							Diagnostics	2Y	5Y	10Y	30Y
							Chart Start	=TEXT(Intraday!$B$7,"yyyy/mm/dd hh:mm")
							Chart End	=TEXT(Intraday!$B$8,"yyyy/mm/dd hh:mm")
							Previous CLS	=TEXT(Intraday!$B$9,"yyyy/mm/dd hh:mm")
							Lookup Start	=TEXT(Intraday!$B$7-Intraday!$B$10,"yyyy/mm/dd hh:mm")
							Raw First	=TEXT(MIN(Raw!A3:A3000),"yyyy/mm/dd hh:mm")	=TEXT(MIN(Raw!D3:D3000),"yyyy/mm/dd hh:mm")	=TEXT(MIN(Raw!G3:G3000),"yyyy/mm/dd hh:mm")	=TEXT(MIN(Raw!J3:J3000),"yyyy/mm/dd hh:mm")
							Raw Last	=TEXT(MAX(Raw!A3:A3000),"yyyy/mm/dd hh:mm")	=TEXT(MAX(Raw!D3:D3000),"yyyy/mm/dd hh:mm")	=TEXT(MAX(Raw!G3:G3000),"yyyy/mm/dd hh:mm")	=TEXT(MAX(Raw!J3:J3000),"yyyy/mm/dd hh:mm")
							Raw Count	=COUNT(Raw!A3:A3000)	=COUNT(Raw!D3:D3000)	=COUNT(Raw!G3:G3000)	=COUNT(Raw!J3:J3000)
							Valid Changes	=COUNT(B5#)	=COUNT(C5#)	=COUNT(D5#)	=COUNT(E5#)
							Missing Changes	=ROWS(A5#)-COUNT(B5#)	=ROWS(A5#)-COUNT(C5#)	=ROWS(A5#)-COUNT(D5#)	=ROWS(A5#)-COUNT(E5#)
							Coverage	=COUNT(B5#)/ROWS(A5#)	=COUNT(C5#)/ROWS(A5#)	=COUNT(D5#)/ROWS(A5#)	=COUNT(E5#)/ROWS(A5#)
							First Matched Time	=IFERROR(TEXT(XLOOKUP(TRUE,ISNUMBER(B5#),A5#),"yyyy/mm/dd hh:mm"),"No Data")	=IFERROR(TEXT(XLOOKUP(TRUE,ISNUMBER(C5#),A5#),"yyyy/mm/dd hh:mm"),"No Data")	=IFERROR(TEXT(XLOOKUP(TRUE,ISNUMBER(D5#),A5#),"yyyy/mm/dd hh:mm"),"No Data")	=IFERROR(TEXT(XLOOKUP(TRUE,ISNUMBER(E5#),A5#),"yyyy/mm/dd hh:mm"),"No Data")
							Last Matched Time	=IFERROR(TEXT(XLOOKUP(TRUE,ISNUMBER(B5#),A5#,"No Data",0,-1),"yyyy/mm/dd hh:mm"),"No Data")	=IFERROR(TEXT(XLOOKUP(TRUE,ISNUMBER(C5#),A5#,"No Data",0,-1),"yyyy/mm/dd hh:mm"),"No Data")	=IFERROR(TEXT(XLOOKUP(TRUE,ISNUMBER(D5#),A5#,"No Data",0,-1),"yyyy/mm/dd hh:mm"),"No Data")	=IFERROR(TEXT(XLOOKUP(TRUE,ISNUMBER(E5#),A5#,"No Data",0,-1),"yyyy/mm/dd hh:mm"),"No Data")
