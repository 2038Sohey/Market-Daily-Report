
Tenor	2Y	5Y	10Y	30Y	Zero	Section	Lower Bound	Upper Bound
Previous CLS	=XLOOKUP(ROUND((Intraday!$B$9-Intraday!$B$10)*1440,0),IFERROR(ROUND(Raw!$A$3:$A$3000*1440,0),-1),IF(ISNUMBER(Raw!$B$3:$B$3000),Raw!$B$3:$B$3000,NA()),NA(),0)	=XLOOKUP(ROUND((Intraday!$B$9-Intraday!$B$10)*1440,0),IFERROR(ROUND(Raw!$D$3:$D$3000*1440,0),-1),IF(ISNUMBER(Raw!$E$3:$E$3000),Raw!$E$3:$E$3000,NA()),NA(),0)	=XLOOKUP(ROUND((Intraday!$B$9-Intraday!$B$10)*1440,0),IFERROR(ROUND(Raw!$G$3:$G$3000*1440,0),-1),IF(ISNUMBER(Raw!$H$3:$H$3000),Raw!$H$3:$H$3000,NA()),NA(),0)	=XLOOKUP(ROUND((Intraday!$B$9-Intraday!$B$10)*1440,0),IFERROR(ROUND(Raw!$J$3:$J$3000*1440,0),-1),IF(ISNUMBER(Raw!$K$3:$K$3000),Raw!$K$3:$K$3000,NA()),NA(),0)		Bounds	=IFERROR(MIN(-1,FLOOR.MATH(AGGREGATE(15,6,B5:E3000,1),1)),-1)	=IFERROR(MAX(1,CEILING.MATH(AGGREGATE(14,6,B5:E3000,1),1)),1)
Change (bp)
Time (ET)	2Y	5Y	10Y	30Y	Zero	Session	LDN Time	LDN Y		NY Time	NY Y
=SEQUENCE(Intraday!$B$17,1,Intraday!$B$7,Intraday!$B$6/1440)	=(XLOOKUP(ROUND(($A$5#-Intraday!$B$10)*1440,0),IFERROR(ROUND(Raw!$A$3:$A$3000*1440,0),-1),IF(ISNUMBER(Raw!$B$3:$B$3000),Raw!$B$3:$B$3000,NA()),NA(),0)-B$2)*100	=(XLOOKUP(ROUND(($A$5#-Intraday!$B$10)*1440,0),IFERROR(ROUND(Raw!$D$3:$D$3000*1440,0),-1),IF(ISNUMBER(Raw!$E$3:$E$3000),Raw!$E$3:$E$3000,NA()),NA(),0)-C$2)*100	=(XLOOKUP(ROUND(($A$5#-Intraday!$B$10)*1440,0),IFERROR(ROUND(Raw!$G$3:$G$3000*1440,0),-1),IF(ISNUMBER(Raw!$H$3:$H$3000),Raw!$H$3:$H$3000,NA()),NA(),0)-D$2)*100	=(XLOOKUP(ROUND(($A$5#-Intraday!$B$10)*1440,0),IFERROR(ROUND(Raw!$J$3:$J$3000*1440,0),-1),IF(ISNUMBER(Raw!$K$3:$K$3000),Raw!$K$3:$K$3000,NA()),NA(),0)-E$2)*100	=IF(ISNUMBER(A5#),0,NA())	Lower	=Intraday!$B$12	=$H$2		=Intraday!$B$13	=$H$2
						Upper	=Intraday!$B$12	=$I$2		=Intraday!$B$13	=$I$2
						-
						-
						Latest	2Y	5Y	10Y	30Y
						Value	=IFERROR(LOOKUP(2,1/ISNUMBER(B5#),B5#),NA())	=IFERROR(LOOKUP(2,1/ISNUMBER(C5#),C5#),NA())	=IFERROR(LOOKUP(2,1/ISNUMBER(D5#),D5#),NA())	=IFERROR(LOOKUP(2,1/ISNUMBER(E5#),E5#),NA())
						-
						-
						-
						-
						Check	Diagnostics	2Y	5Y	10Y	30Y
							Chart Start	=TEXT(Intraday!$B$7,"yyyy/mm/dd hh:mm")
							Chart End	=TEXT(Intraday!$B$8,"yyyy/mm/dd hh:mm")
							Previous CLS	=TEXT(Intraday!$B$9,"yyyy/mm/dd hh:mm")
							Lookup Start	=TEXT(Intraday!$B$7-Intraday!$B$10,"yyyy/mm/dd hh:mm")
							Raw First	=IF(COUNT(Raw!A3:A3000)>0,TEXT(MIN(Raw!A3:A3000),"yyyy/mm/dd hh:mm"),"No Data")	=IF(COUNT(Raw!D3:D3000)>0,TEXT(MIN(Raw!D3:D3000),"yyyy/mm/dd hh:mm"),"No Data")	=IF(COUNT(Raw!G3:G3000)>0,TEXT(MIN(Raw!G3:G3000),"yyyy/mm/dd hh:mm"),"No Data")	=IF(COUNT(Raw!J3:J3000)>0,TEXT(MIN(Raw!J3:J3000),"yyyy/mm/dd hh:mm"),"No Data")
							Raw Last	=IF(COUNT(Raw!A3:A3000)>0,TEXT(MAX(Raw!A3:A3000),"yyyy/mm/dd hh:mm"),"No Data")	=IF(COUNT(Raw!D3:D3000)>0,TEXT(MAX(Raw!D3:D3000),"yyyy/mm/dd hh:mm"),"No Data")	=IF(COUNT(Raw!G3:G3000)>0,TEXT(MAX(Raw!G3:G3000),"yyyy/mm/dd hh:mm"),"No Data")	=IF(COUNT(Raw!J3:J3000)>0,TEXT(MAX(Raw!J3:J3000),"yyyy/mm/dd hh:mm"),"No Data")
							Raw Count	=COUNT(Raw!A3:A3000)	=COUNT(Raw!D3:D3000)	=COUNT(Raw!G3:G3000)	=COUNT(Raw!J3:J3000)
							Valid Changes	=COUNT(B5#)	=COUNT(C5#)	=COUNT(D5#)	=COUNT(E5#)
							Missing Changes	=ROWS(A5#)-COUNT(B5#)	=ROWS(A5#)-COUNT(C5#)	=ROWS(A5#)-COUNT(D5#)	=ROWS(A5#)-COUNT(E5#)
							Coverage	=COUNT(B5#)/ROWS(A5#)	=COUNT(C5#)/ROWS(A5#)	=COUNT(D5#)/ROWS(A5#)	=COUNT(E5#)/ROWS(A5#)
							First Matched Time	=IFERROR(TEXT(XLOOKUP(TRUE,ISNUMBER(B5#),A5#),"yyyy/mm/dd hh:mm"),"No Data")	=IFERROR(TEXT(XLOOKUP(TRUE,ISNUMBER(C5#),A5#),"yyyy/mm/dd hh:mm"),"No Data")	=IFERROR(TEXT(XLOOKUP(TRUE,ISNUMBER(D5#),A5#),"yyyy/mm/dd hh:mm"),"No Data")	=IFERROR(TEXT(XLOOKUP(TRUE,ISNUMBER(E5#),A5#),"yyyy/mm/dd hh:mm"),"No Data")
							Last Matched Time	=IFERROR(TEXT(XLOOKUP(TRUE,ISNUMBER(B5#),A5#,NA(),0,-1),"yyyy/mm/dd hh:mm"),"No Data")	=IFERROR(TEXT(XLOOKUP(TRUE,ISNUMBER(C5#),A5#,NA(),0,-1),"yyyy/mm/dd hh:mm"),"No Data")	=IFERROR(TEXT(XLOOKUP(TRUE,ISNUMBER(D5#),A5#,NA(),0,-1),"yyyy/mm/dd hh:mm"),"No Data")	=IFERROR(TEXT(XLOOKUP(TRUE,ISNUMBER(E5#),A5#,NA(),0,-1),"yyyy/mm/dd hh:mm"),"No Data")
							Baseline Status	=IF(ISNUMBER(B2),"OK","Missing")	=IF(ISNUMBER(C2),"OK","Missing")	=IF(ISNUMBER(D2),"OK","Missing")	=IF(ISNUMBER(E2),"OK","Missing")
							End Point Status	=IFERROR(IF(ISNUMBER(INDEX(B5#,ROWS(A5#))),"OK","Missing"),"Missing")	=IFERROR(IF(ISNUMBER(INDEX(C5#,ROWS(A5#))),"OK","Missing"),"Missing")	=IFERROR(IF(ISNUMBER(INDEX(D5#,ROWS(A5#))),"OK","Missing"),"Missing")	=IFERROR(IF(ISNUMBER(INDEX(E5#,ROWS(A5#))),"OK","Missing"),"Missing")
