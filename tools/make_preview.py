# Vẽ docs/preview.png: mô phỏng tay src/ui.cpp (cùng toạ độ, cùng font) với dữ liệu mẫu.
# Sửa src/ui.cpp thì phải sửa cả file này.
# python tools/make_preview.py docs/preview.png
import math
import sys
from PIL import Image, ImageDraw, ImageFont
def F(sz,w):
    f=ImageFont.truetype(r"C:\Windows\Fonts\CascadiaMono.ttf",sz); f.set_variation_by_axes([w]); return f
f12,f15,f26=(F(12,400),7),(F(15,600),9),(F(26,700),15)
BG,CARD,LINE,TEXT,DIM,CORAL,GREEN,AMBER,RED,DARK='#12151A','#1F242C','#39414D','#F2EFE8','#9AA3AF','#E07B56','#6CC49A','#F2B84B','#F0635A','#23130D'
class S:
    def __init__(s): s.i=Image.new('RGB',(320,240),BG); s.d=ImageDraw.Draw(s.i)
    def rr(s,x,y,w,h,r,c,o=None): s.d.rounded_rectangle((x,y,x+w-1,y+h-1),r,fill=c,outline=o)
    def put(s,f,x,y,c,t,mw=320):
        n=mw//f[1]
        if len(t)>n: t=t[:n-1]+'…'
        for k,ch in enumerate(t): s.d.text((x+k*f[1],y),ch,font=f[0],fill=c)
    def R(s,f,r,y,c,t): s.put(f,r-len(t)*f[1],y,c,t)
    def C(s,f,x,y,c,t): s.put(f,x-len(t)*f[1]//2,y,c,t)
    def wrap(s,f,x,y,mw,ln,lh,c,t):
        n=mw//f[1]
        for i in range(ln):
            if not t: return
            if i==ln-1 or len(t)<=n: return s.put(f,x,y,c,t,mw)
            k=t.rfind(' ',0,n+1); k=k if k>0 else n
            s.put(f,x,y,c,t[:k]); t=t[k:].lstrip(); y+=lh
    def head(s,t): s.d.ellipse((9,12,17,20),fill=GREEN); s.put(f15,24,7,TEXT,t); s.R(f15,311,7,TEXT,'12:57')
    def mic(s,c):
        s.rr(252,8,5,9,2,c); s.d.arc((249,11,259,20),0,180,fill=c); s.d.line((254,20,254,23),fill=c); s.d.line((251,23,257,23),fill=c)
    def nav(s,p):
        s.d.line((0,210,320,210),fill=LINE)
        for i,n in enumerate(['Chính','Công việc','Cài đặt']):
            cx=320*(2*i+1)//6
            if i==p: s.d.rectangle((cx-32,210,cx+31,212),fill=CORAL)
            s.C(f12,cx,219,TEXT if i==p else DIM,n)
    def prog(s,x,y,w,a,b,c):
        t=f'{a}/{b}'; bw=w-len(t)*7-8; s.rr(x,y+5,bw,5,2,LINE); s.rr(x,y+5,bw*a//b,5,2,c); s.R(f12,x+w,y,DIM,t)
    def mas(s,cx,cy,wait):
        b=AMBER if wait else CORAL; arm=-12 if wait else 3
        s.rr(cx-22,cy+24,9,11,3,b); s.rr(cx+13,cy+24,9,11,3,b); s.rr(cx-40,cy+1+arm,12,9,4,b); s.rr(cx+28,cy+1+(arm if wait else -arm),12,9,4,b); s.rr(cx-32,cy-27,64,54,14,b)
        for q in(-1,1): s.rr(cx+q*14+(0 if wait else 3)-4,cy-12,8,16 if wait else 13,4,DARK)
        s.d.ellipse((cx-4,cy+10,cx+4,cy+18),fill=DARK) if wait else s.rr(cx-6,cy+11,12,3,1,DARK)
    def card(s,x,l,p,left,frac,txt,col,proj):
        s.rr(x,126,148,76,8,CARD); s.put(f12,x+10,133,DIM,l); s.R(f12,x+138,133,DIM,'còn '+left)
        s.put(f26,x+10,148,TEXT,f'{p}%'); s.R(f12,x+138,158,col,txt); s.rr(x+10,185,128,8,4,LINE)
        s.rr(x+10,185,128*proj//100,8,4,'#7A4A38' if p<80 else '#7D6432'); s.rr(x+10,185,128*p//100,8,4,CORAL if p<80 else AMBER)
        mx=x+10+int(128*frac); s.d.rectangle((mx-1,181,mx,196),fill=TEXT)
    def agents(s,n):
        if not n: return s.wrap(f12,106,74,206,2,15,DIM,'Chạy lệnh: Chạy toàn bộ test của trang đăng nhập')
        s.put(f12,106,74,DIM,'Sửa LoginPage.tsx',206); s.put(f12,106,89,TEAL,f'+{n} trợ lý phụ đang chạy',206)
        for k in range(n):
            x,y=54-(n*22-6)//2+k*22,107-k%2; s.rr(x+3,y+10,3,5,1,TEAL); s.rr(x+10,y+10,3,5,1,TEAL); s.rr(x,y,16,12,4,TEAL); s.d.rectangle((x+4,y+3,x+5,y+6),fill=DARK); s.d.rectangle((x+10,y+3,x+11,y+6),fill=DARK)
    def tile(s,i,l):
        x,y=8+i%2*156,36+i//2*57; s.rr(x,y,148,52,8,CARD); s.put(f12,x+10,y+5,DIM,l,132); return x,y+22
    def step(s,i,l,v):
        x,y=s.tile(i,l); s.C(f12,x+74,y+5,TEXT,v)
        for bx,t in((x+8,'-'),(x+100,'+')): s.rr(bx,y,40,25,6,LINE); s.C(f15,bx+20,y+3,TEXT,t)
    def but(s,i,l,v,on=0): x,y=s.tile(i,l); s.rr(x+8,y,132,25,6,CORAL if on else LINE); s.C(f12,x+74,y+5,DARK if on else TEXT,v)
    def pair(s,i,a,b,u='Bật',v='Bật',on=1):
        x,y=s.tile(i,a); s.R(f12,x+138,y-17,DIM,b)
        for k in(0,1): s.rr(x+8+k*69,y,63,25,6,CORAL if on else LINE); s.C(f12,x+39+k*69,y+5,DARK if on else TEXT,v if k else u)
TEAL='#5DB7C9'
def home(wait=0,n=0):
    s=S(); s.head('Trợ lý Claude'); s.mas(54,67 if n else 76,wait); s.put(f15,106,36,AMBER if wait else CORAL,'Cần cậu xem' if wait else 'Đang làm việc'); s.put(f12,106,57,TEXT,'Thêm trang đăng nhập cho web',206)
    s.agents(n); s.prog(106,106,206,4,5,CORAL); s.card(8,'5 giờ',62,'2g50',.433,'hết 14:17',AMBER,100); s.card(164,'Tuần',35,'4n0g',.429,'đủ dùng',GREEN,81); s.nav(0); return s
def multi():
    s=S(); s.head('Trợ lý Claude'); s.mas(54,67,0); s.C(f12,54,107,TEAL,'Gọi “Mavis”'); s.put(f15,106,33,CORAL,'2 phiên đang làm',206)
    for i,(n,ac,st) in enumerate([('Thêm trang đăng nhập cho web','Sửa LoginPage.tsx','4/5'),('Viết tài liệu API','Đọc openapi.yaml','2/6')]):
        y=54+i*33; s.rr(106,y+3,3,26,1,CORAL); s.put(f12,115,y,TEXT,n,169); s.R(f12,312,y,DIM,st); s.put(f12,115,y+15,DIM,ac,197)
    s.card(8,'5 giờ',62,'2g50',.433,'hết 14:17',AMBER,100); s.card(164,'Tuần',35,'4n0g',.429,'đủ dùng',GREEN,81); s.nav(0); return s
a=home(0,2); b=S(); b.head('Công việc (4)')
for i,(n,t,ac,c) in enumerate([('Rà soát lỗi thanh toán của cửa hàng','15p','Chờ cậu cho phép: Chạy lệnh: Đẩy code lên GitHub',AMBER),('Thêm trang đăng nhập cho web','6p','Sửa LoginPage.tsx',CORAL),('Viết tài liệu API','1g05','Đã xong, chờ việc mới',GREEN),('Dọn dẹp cơ sở dữ liệu','2n3g','Đã xong, chờ việc mới',GREEN)]):
    y=34+i*43; b.rr(8,y,304,39,7,CARD); b.rr(8,y,5,39,2,c); b.put(f12,22,y+4,TEXT,n,278-len(t)*7); b.R(f12,304,y+4,DIM,t); b.put(f12,22,y+20,AMBER if c==AMBER else DIM,ac,240 if c==CORAL else 282); c==CORAL and b.R(f12,304,y+20,TEAL,'+2 phụ')
b.nav(1)
e=S(); e.head('< Quay lại'); e.put(f15,12,36,CORAL,'Đang làm việc'); e.R(f12,308,38,DIM,'6p'); e.put(f12,12,58,TEXT,'Thêm trang đăng nhập cho web',296); e.put(f12,12,74,DIM,'Sửa LoginPage.tsx',296); e.rr(8,93,304,91,8,CARD)
for i,(n,ac,t) in enumerate([('Tìm chỗ xử lý phiên đăng nhập','Đọc session.ts','2p'),('Viết test cho LoginPage','Chạy lệnh: Chạy test đăng nhập','0p')]):
    y=96+i*29; e.rr(16,y+4,3,21,1,TEAL); e.put(f12,26,y,TEXT,n,250); e.R(f12,304,y,DIM,t); e.put(f12,26,y+14,DIM,ac,278)
e.prog(12,187,296,4,5,CORAL); e.nav(1)
c=S(); c.head('Cài đặt'); c.step(0,'Độ sáng','78%'); c.step(1,'Âm lượng','60%'); c.pair(2,'Đèn báo','Giọng đọc'); c.pair(3,'Im ban đêm','Gọi tên'); c.pair(4,'Màn hình','Ngôn ngữ','Lật','Việt',0); c.but(5,'Hạn mức: 1p trước','Cập nhật'); c.nav(2)
d=home(1); d.rr(12,48,296,122,10,BG); d.rr(13,49,294,120,10,CARD,AMBER); d.put(f15,26,60,AMBER,'Claude cần cậu'); d.wrap(f12,26,86,268,3,17,TEXT,'Rà soát lỗi thanh toán: Chờ cậu cho phép: Chạy lệnh: Đẩy code lên GitHub'); d.R(f12,296,146,DIM,'Chạm để đóng')
def voice(st,q='',t=''):
    s=S(); s.head('Trợ lý Claude'); s.mas(54,74 if st==0 else 62,0)
    if st:  # đang đọc: miệng và sóng âm chạy theo tiếng
        s.d.rectangle((44,70,64,80),fill=CORAL); s.d.ellipse((47,71,61,81),fill=DARK)
        for i in range(9): h=int(4+13*abs(math.sin(i*1.3+.5))); s.rr(28+i*6,111-h//2,3,h,1,TEAL)
    if st==0:
        s.d.rounded_rectangle((8,30,99,121),14,outline=TEAL,width=2); s.d.ellipse((106,41,114,49),fill=RED); s.put(f15,121,36,TEXT,'Đang nghe cậu')
        for i in range(26): h=int(4+30*abs(math.sin(i*.9)*math.sin(i*.33+.4))); s.rr(106+i*8,76-h//2,4,h,2,TEAL)
        s.put(f12,106,104,DIM,'Nói xong tự dừng. Chạm: hủy',206)
    else:
        s.rr(100,32,218,90,8,CARD); s.d.polygon([(100,68),(100,82),(93,75)],fill=CARD); s.put(f12,108,37,DIM,f'“{q}”',200); s.d.line((108,54,308,54),fill=LINE); s.wrap(f12,108,58,200,4,15,TEXT,t)
    s.card(8,'5 giờ',62,'2g50',.433,'hết 14:17',AMBER,100); s.card(164,'Tuần',35,'4n0g',.429,'đủ dùng',GREEN,81); s.nav(0); return s
p=S(); p.head('Trợ lý Claude'); p.mas(54,67,0); p.C(f12,54,107,TEAL,'Gọi “Mavis”'); p.put(f15,106,33,TEAL,'Sắp tới',120); p.R(f12,312,36,DIM,'hôm nay 2')
for i,(t,n) in enumerate([('14:00','Họp nhóm đồ án'),('16:30','Nộp báo cáo'),('Mai','Ôn từ vựng')]):
    y=55+i*20; p.put(f12,106,y,DIM if i else TEAL,t); p.put(f12,150,y,TEXT,n,162)
p.card(8,'5 giờ',62,'2g50',.433,'hết 14:17',AMBER,100); p.card(164,'Tuần',35,'4n0g',.429,'đủ dùng',GREEN,81); p.nav(0)
r=home(1); r.rr(12,40,296,138,10,BG); r.rr(13,41,294,136,10,CARD,TEAL); r.put(f15,26,51,TEAL,'Còn 15 phút'); r.R(f12,296,53,DIM,'14:00'); r.wrap(f15,26,76,268,2,19,TEXT,'Họp nhóm đồ án')
for x,w,t in ((26,164,'Nhắc lại sau 10 phút'),(198,98,'Đóng')): r.rr(x,132,w,34,7,LINE); r.C(f12,x+w//2,142,TEXT,t)
L=[a,multi(),b,e,d,c,voice(0),voice(1,'Còn bao nhiêu hạn mức','38 percent left, sir, and 65 for the week.'),voice(1,'what is Nexus doing','Nexus is running its tests, sir. Step 4 of 6.'),p,r,voice(1,'what do I have today','Two today, sir. First, Họp nhóm đồ án at 14:00.')]
for i,s in enumerate(L): s.mic(RED if i==6 else DIM if i in (7,8,11) else TEAL)
o=Image.new('RGB',(2*3*328+8,2*4*248+8),'#6b7280')
for i,s in enumerate(L): o.paste(s.i.resize((640,480),0),(8+(i%3)*656,8+(i//3)*496))
o.save(sys.argv[1])
