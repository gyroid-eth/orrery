"""Original Moonrise festival art. Run with Pillow and the Windows font directory."""
import os
from pathlib import Path
from random import Random
from math import cos, sin, pi
from PIL import Image, ImageDraw, ImageFont, ImageColor, ImageChops

S = 2
ink, cream, coral, gold, aqua = '#102439','#fff4da','#ff6847','#ffbf50','#56e0c5'


def start(color):
    global im, pen
    im = Image.new('RGB', (900*S,500*S),color)
    pen = ImageDraw.Draw(im)


def pts(values):
    return tuple(round(v*S) for v in values)


def box(x,y,w,h,c,r=0):
    pen.rounded_rectangle(pts((x,y,x+w,y+h)),radius=S*r,fill=c)


def dot(x,y,r,c):
    pen.ellipse(pts((x-r,y-r,x+r,y+r)),fill=c)


def line(points,w,c):
    pen.line(pts(points),width=round(w*S),fill=c,joint='curve')


def poly(points,c):
    pen.polygon(pts(points),fill=c)


def text(x,y,s,size,c=ink,font='bahnschrift',anchor='lm'):
    folder = Path(os.environ.get('MOONRISE_FONTS', '/mnt/c/Windows/Fonts'))
    filename = font + ('.ttc' if font.startswith('meiryo') else '.ttf')
    f = ImageFont.truetype(str(folder / filename), size*S)
    pen.text(pts((x,y)),s,font=f,fill=c,anchor=anchor)


def pine(x,y,h,c):
    for k in range(3):
        a=y-h+k*h*.21
        b=h*(.16+.05*k)
        poly([x,a,x-b,a+h*.46,x+b,a+h*.46],c)
    line([x,y-h/2,x,y],h*.07,c)


def star(x,y,r,c):
    poly([x,y-r,x+r*.17,y-r*.18,x+r*.72,y,x+r*.17,y+r*.18,x,y+r,x-r*.17,y+r*.18,x-r*.72,y,x-r*.17,y-r*.18],c)


def word(v, language):
    """The observation journal, laid out as a landscape Word handout."""
    ja = language == "ja"
    start("#fff9e9")
    box(0,0,20,500,"#248983")
    text(59,54,"MOONRISE    /    FIELD NOTES",24,"#20736d")
    text(57,120,"月の観察カード" if ja else "Moon journal",54,ink,"meiryob")
    line([60,171,840,171],3,ink)
    for i,(jp,en) in enumerate([("日付","Date"),("時刻","Time"),("場所","Place")]):
        x=60+280*i
        text(x,211,jp if ja else en,26,ink,"meiryob")
        line([x+85,228,x+221,228],2,"#759093")
    box(60,269,780,169,"#e1eee6",12)
    text(84,309,"見つけたもの" if ja else "What did you see?",29,ink,"meiryob")
    for x,ja_label,en_label in [(89,"海","Seas"),(292,"クレーター","Craters"),(610,"山","Mountains")]:
        if v:
            box(x,362,33,33,"#19726e",4)
            box(x+4,366,25,25,"#fff9e9",2)
        text(x+49,380,ja_label if ja else en_label,28,ink,"meiryob")
    for i,c in enumerate([ink,"#20736d",coral,gold]):
        dot(633+i*57,97,23,c)
        if i<3:
            dot(641+i*57,90,18,"#fff9e9")
    text(840,468,"MOONRISE    /    01",19,ink,anchor="rm")


def slides(v, language):
    """A projected slide showing three stages of a total lunar eclipse."""
    ja = language == "ja"
    start("#f4f2e5")
    box(0,0,900,172,"#152040")
    text(53,47,"MOONRISE    /    NIGHT CLASS",23,aqua)
    text(50,116,"皆既月食のしくみ" if ja else "Total lunar eclipse",49,cream,"meiryob")
    line([56,173,845,173],2,"#566583")
    line([80,306,820,306],3,"#465176")
    for i,(jp,en) in enumerate([("部分食","Partial"),("皆既食","Totality"),("部分食","Partial")]):
        x=167+283*i
        red=v and i==1
        dot(x,306,99,coral if red else "#404e73")
        dot(x,306,92,"#ef8150" if red else cream)
        for dx,dy,r in [(-31,-28,29),(15,14,20),(47,-8,8),(-38,40,15)]:
            dot(x+dx,306+dy,r,"#cd502c" if red else "#e7cc94")
        if i!=1:
            # Clip the Earth's shadow to the lunar disc.
            layer=Image.new("L",im.size)
            ImageDraw.Draw(layer).ellipse(pts((x-92,214,x+92,398)),fill=255)
            offset=x+(68 if not i else -68)
            shadow=Image.new("L",im.size)
            ImageDraw.Draw(shadow).ellipse(pts((offset-96,210,offset+96,402)),fill=255)
            im.paste("#343458",(0,0,*im.size),ImageChops.multiply(layer,shadow))
        text(x,453,jp if ja else en,30,"#b6391e" if i==1 else ink,"meiryob","mm")


def poster(v, language):
    ja = language == "ja"
    start(ink)
    rand=Random(39)
    a,b=map(ImageColor.getrgb,('#071634','#9066a3'))
    for y in range(500):
        line([0,y,900,y],1,tuple(round(i+(j-i)*(y/500)**1.8) for i,j in zip(a,b)))
    for _ in range(230):
        x,y=rand.randrange(900),rand.randrange(400)
        if x>445 or y>300: dot(x,y,rand.choice([.6,1,1.6]),cream)
    for x,y,h in [(451,77,13),(510,164,20),(845,60,9),(817,289,13),(463,250,8)]:
        star(x,y,h,cream)
    r=136 if v else 69
    dot(685,180,r+9,'#655078')
    dot(685,180,r,cream)
    for x,y,k in [(-.46,-.46,.18),(.35,.48,.25),(.62,-.25,.11),(-.63,.13,.08),(-.22,-.7,.06),(.08,.31,.08)]:
        dot(685+r*x,180+r*y,k*r,'#f2deba')
    poly([0,368,145,320,234,353,415,300,492,340,627,243,684,285,711,264,808,335,900,283,900,500,0,500],'#565487')
    poly([486,343,627,243,600,288,568,291,544,325],'#b1b0df')
    poly([0,360,131,329,296,395,415,344,513,388,684,312,795,369,900,320,900,500,0,500],'#25375e')
    for x in range(0,930,12):
        pine(x,440+35*sin(x/83),rand.randrange(30,100),'#142b4a')
    poly([0,400,163,413,302,447,462,458,627,408,809,395,900,430,900,500,0,500],'#091a30')
    dot(724,379,67,'#b2afce')
    box(657,379,134,45,'#787da2')
    box(650,421,150,28,'#091a30')
    poly([697,317,721,312,757,379,731,379],ink)
    line([734,347,695,277],22,ink)
    line([684,281,706,270],9,coral)
    box(650,373,148,8,cream)
    for x in range(668,780,23): box(x,391,12,10,gold)
    for x,h in [(838,156),(874,114),(586,86),(619,148),(543,57)]:
        pine(x,440,h,'#091a30')
    text(48,57,'MOONRISE    /    NIGHT  01',22,aqua)
    text(40,153,'月の観望会' if ja else 'Moon watch',75 if ja else 58,cream,'meiryob')
    text(48,237,'09.18     19:00    –    21:00',32,cream)
    tag=coral if v else '#99a4be'
    poly([48,287,211,287,233,320,211,353,48,353],tag)
    dot(207,320,6,ink)
    text(125,320,'要予約' if ja else 'RSVP',30,ink,'meiryob','mm')
    if not v:
        box(48,415,259,53,cream,4)
        text(177,442,'北口集合' if ja else 'North gate',24,ink,'meiryob','mm')
    if v:
        box(620,425,212,52,cream,26)
        text(726,451,'北口集合' if ja else 'North gate',23,ink,'meiryob','mm')


def trail(v, language, bridge_only=False):
    ja = language == "ja"
    start('#eae7cf')
    rand=Random(401)
    for x,y,r in [(30,405,307),(878,50,285),(674,426,202)]:
        for n in range(9):
            rad=r-n*21
            coords=[]
            for j in range(161):
                t=pi*j/80
                q=rad+sin(4*t)*18+cos(7*t)*9
                coords.extend([x+q*cos(t),y+q*sin(t)])
            line(coords,1,'#c9cdb1')
    river=[-10,90,142,132,277,105,357,164,424,257,442,362,555,416,568,522]
    for w,c in [(60,cream),(49,'#68b7c8'),(2,'#bce6dd')]: line(river,w,c)
    for x,y in [(237,236),(320,377),(686,404),(771,322),(516,90),(76,275),(841,232)]:
        for _ in range(14):
            pine(x+rand.randrange(-72,72),y+rand.randrange(-40,35),rand.randrange(23,55),rand.choice(['#488672','#266758','#759d78']))
    path=[119,395,181,343,306,313,380,277,497,239,590,250,674,195,754,154]
    box(28,25,323,76,ink,10)
    text(47,64,'月の観望会' if ja else 'Moon watch',31 if ja else 24,cream,'meiryob')
    text(228,64,'TRAIL  01',21,aqua)
    if v:
        line([368,280,493,241],58 if bridge_only else 38,ink)
        line([368,280,493,241],48 if bridge_only else 30,coral if bridge_only else '#bd8350')
        for i in range(10): line([370+i*13,265-i*4,379+i*13,294-i*4],2,cream)
    if bridge_only:
        v=False
    line(path,20 if v else 9,cream)
    line(path,11 if v else 5,coral if v else '#788493')
    for x,y in [(119,395),(590,250),(754,154)]:
        dot(x,y,17,ink)
        dot(x,y,8,cream)
    for x,y,s in [(64,416,'北口'),(696,74,'観測台')]:
        box(x,y,124,51,ink,9)
        text(x+62,y+26,s if ja else ('North gate' if x==64 else 'Lookout'),23 if ja else 18,cream,'meiryob','mm')
    if v:
        dot(590,196,33,coral)
        box(571,183,32,21,cream,4)
        pen.arc(pts([593,185,612,201]),270,90,cream,4*S)
        line([569,210,607,210],3,cream)
    text(837,48,'N',21)
    poly([843,65,832,103,843,96,854,103],ink)


def kit(v, language):
    start('#102d43')
    for i in range(0,900,25): line([i,0,i,500],.6,'#234258')
    for i in range(0,500,25): line([0,i,900,i],.6,'#234258')
    text(37,44,'MOONRISE     /     SCOPE   01',24,aqua)
    text(860,44,'組立図' if language=="ja" else 'Assembly',24,cream,'meiryob','rm')
    line([38,77,861,77],1,'#8caeb9')
    x,y=442,280
    span=180 if v else 89
    for dx in [-span,0,span]:
        line([x,y,x+dx,450],21,'#83a3b4')
        line([x+dx*.57,377,x+dx,450],13,cream)
        box(x+dx-18,444,36,11,'#7798ac',4)
    box(423,195,38,87,'#829daf',8)
    dot(x,y,34,ink)
    dot(x,y,27,gold)
    dot(x,y,10,ink)
    def tube(l,r,h,c):
        points=[]
        for a,b in [(l,-h),(r,-h),(r,h),(l,h)]:
            points.extend([433+a*.952+b*.305,207-a*.305+b*.952])
        poly(points,c)
    tube(-283,223,19,'#668695')
    tube(-184,175,54,cream)
    tube(-184,175,34,'#dee4da')
    tube(-194,-165,58,'#47657b')
    tube(-296,-270,28,gold)
    tube(132,213,67 if v else 54,coral if v else '#7895a4')
    tube(198,219,67 if v else 54,ink)
    tube(-23,7,58,'#46637a')
    if v:
        line([353,179,341,140],15,ink)
        line([295,155,394,123],22,gold)
        line([393,110,402,135],10,cream)
    for a,b,c,d,s in [(332,141,215,135,'照準器'),(605,143,729,133,'フード'),(442+span,432,720,380,'三脚')]:
        line([a,b,c,d],2,aqua)
        dot(a,b,5,aqua)
        word = s if language=="ja" else {'照準器':'Finder','フード':'Hood','三脚':'Tripod'}[s]
        text(c+(12 if c>a else -12),d,word,24,cream,'meiryob','lm' if c>a else 'rm')
