"""Original deterministic geometric artwork. No remote assets or dependencies."""
import math,random
from pathlib import Path
root=Path(__file__).resolve().parents[1]/'static'/'art';root.mkdir(parents=True,exist_ok=True)
palettes=[('#e4cfac','#3c342b','#bb7750'),('#cdd8bf','#45604a','#d99247'),('#201629','#db87e7','#8c9be8'),('#e1b4ac','#8d394a','#f6e5ce'),('#d7e0e7','#344d77','#af7654'),('#252b2c','#c3d9cd','#7e9b87'),('#edb66d','#6e3926','#f7dfaf'),('#e9e4d8','#323b3b','#cb5743'),('#142c52','#9fbeec','#e5e9e3'),('#d6b8dd','#644773','#f7d2a3'),('#b9d7d1','#245d5a','#ce765a'),('#dc7256','#502b2d','#f5d3a2'),('#1d3240','#f4bd67','#88c9c2'),('#e1deef','#524a9d','#d67b99'),('#132d26','#e5d4a9','#8cba8b')]
for i in range(300):
 r=random.Random(87021+i); bg,fg,ac=palettes[i%len(palettes)]; t=(i//len(palettes))%20; a=[]; n=r.randint(8,15); ang=r.randint(-65,65)
 def circle(x,y,rad,fill='none',stroke=fg,w=1.5):a.append(f'<circle cx="{x}" cy="{y}" r="{rad}" fill="{fill}" stroke="{stroke}" stroke-width="{w}"/>')
 def path(d,fill='none',stroke=fg,w=1.5):a.append(f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="{w}"/>')
 def rect(x,y,w,h,fill,stroke='none',tr=''):a.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{stroke}" transform="{tr}"/>')
 if t==0:
  for j in range(n):circle(120,120,12+j*8)
  rect(114,-30,12,300,bg,tr=f'rotate({ang} 120 120)')
 elif t==1:
  circle(175,50,31,ac,'none')
  for j in range(8):path(f'M{j*40-130} 240 L{j*40-20} {r.randint(15,55)} L{j*40+100} 240',w=2)
 elif t in (2,3):
  for j in range(n):a.append(f'<ellipse cx="120" cy="120" rx="{12+j*7 if t==2 else 27}" ry="{105-j*4 if t==2 else 103}" fill="none" stroke="{fg}" stroke-width="1.6" transform="rotate({ang+j*(15 if t==3 else 0)} 120 120)"/>')
  circle(120,120,8,ac,'none')
 elif t==4:
  circle(r.randint(135,190),52,34,ac,'none');path('M0 180 L65 75 L130 179 L190 112 L240 172 V240 H0Z',fg,'none');path('M0 211 L78 155 L145 218 L240 177',stroke=bg,w=3)
 elif t in (5,9):
  for j in range(20):path(f'M-10 {j*14} C {r.randint(60,170)} {j*14-55} {r.randint(50,180)} {j*14+55} 250 {j*14}',w=1.6 if t==5 else 3)
 elif t==6:
  circle(120,120,92,fg,'none')
  for j in range(12):rect(0,j*22,240,r.randint(5,12),bg)
 elif t==7:
  for j in range(12):rect(15+j*8,15+j*8,210-j*16,210-j*16,'none',fg,f'rotate({j*7+ang} 120 120)')
 elif t==8:
  for j in range(80):circle(r.randrange(240),r.randrange(240),r.choice([.8,1,2]),ac,'none')
  circle(120,120,68);a.append(f'<ellipse cx="120" cy="120" rx="105" ry="23" fill="none" stroke="{fg}" stroke-width="2" transform="rotate({ang} 120 120)"/>')
 elif t==10:
  for j in range(100):circle(12+j%10*24,12+j//10*24,round(2+9*abs(math.sin(j*.3+i)),2),fg if j%3 else ac,'none')
 elif t==11:
  for j in range(10):path(f'M{j*43-140} 0 L{j*43-30} 120 L{j*43-140} 240',w=10)
 elif t==12:
  for j in range(16):rect(j*16,0,r.randint(3,13),240,fg if j%2 else ac,tr=f'rotate({ang} 120 120)')
 elif t==13:
  for j in range(10):circle(r.randint(0,240),r.randint(0,240),r.randint(12,65),ac if j%3==0 else 'none',fg,2)
 elif t==14:
  for j in range(12):path(f'M120 120 L{120+int(170*math.cos(j*math.pi/6+ang))} {120+int(170*math.sin(j*math.pi/6+ang))}',w=6)
  circle(120,120,38,bg,fg,2)
 elif t==15:
  for j in range(25):rect((j%5)*48,(j//5)*48,48,48,fg if (j+j//5)%2 else bg)
  circle(120,120,61,ac,bg,2)
 elif t==16:
  for j in range(12):path(f'M{j*20} 240 Q{r.randint(0,240)} 80 {r.randint(10,230)} 0',w=2)
 elif t==17:
  for j in range(24):rect(j*11,120-r.randint(10,110),7,r.randint(20,110),fg if j%2 else ac)
 elif t==18:
  for j in range(10):path(f'M0 {j*24} L{r.randint(50,150)} {j*24-35} L240 {j*24+20}',w=3)
 else:
  for j in range(9):circle(120+int(58*math.cos(j*2*math.pi/9)),120+int(58*math.sin(j*2*math.pi/9)),55,'none',fg,2)
  circle(120,120,12,ac,'none')
 # Subtle registration lines keep the visual language consistent.
 path('M8 20 V8 H20 M220 8 H232 V20 M8 220 V232 H20 M220 232 H232 V220',stroke=ac,w=1)
 (root/f'{i:03d}.svg').write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 240"><rect width="240" height="240" fill="{bg}"/>'+''.join(a)+'</svg>')
