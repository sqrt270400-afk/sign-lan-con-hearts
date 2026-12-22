// Offline skinning + orthographic portrait renderer. Same source for Tk and WebAssembly.
// Model-space metres: X screen right, Y up, Z towards the camera.
#ifdef __wasm__
#define API __attribute__((visibility("default")))
#else
#define API __declspec(dllexport)
int _tls_index;
int __stdcall _DllMainCRTStartup(void *module, unsigned long reason, void *reserved){ return 1; }
int _fltused;
#endif
typedef unsigned char byte;
typedef unsigned int U;
typedef struct { float x,y,z; } V;
typedef struct { V a,b,c; } M;
typedef struct { M m; V t; } Transform;
typedef struct { V p,n; float u,v,w[4]; byte bone[4]; } Vertex;
typedef struct { U id; V p,n; } Delta;
typedef struct { V p,n; float u,v; } Screen;
typedef struct {
    U count, indices, dim;
    Vertex *v; U *tri; byte *rgba;
    U num[9]; Delta *changes[9];
} Mesh;

#define MAX_VERT 18000
#define MAX_PIX (1280*900)
static union { U align; byte data[36*1024*1024]; } model;
static Mesh mesh[8];
static Screen work[MAX_VERT];
static Transform bones[67];
static V *pivot;
static float depth[MAX_PIX];
static byte pixels[MAX_PIX*4];
static int ready;
API byte *buffer(void){ return model.data; }

API int load(U length){
    ready=0;
    if(length>sizeof model || length<808 || *(U*)model.data!=0x3330595a) return 0;
    pivot=(V*)(model.data+4);
    U off=808;
    #define TAKE(ptr, n) do { U amount=(n); if(amount>length-off) return 0; ptr=(void*)(model.data+off); off+=amount; } while(0)
    for(int i=0;i<8;i++){
        Mesh *s=&mesh[i];
        U *h;
        TAKE(h,12);
        s->count=h[0]; s->indices=h[1]; s->dim=h[2];
        if(!h[0]||h[0]>MAX_VERT||h[1]>100000||h[1]%3||!h[2]||h[2]>2048) return 0;
        TAKE(s->v,h[0]*sizeof(Vertex)); TAKE(s->tri,h[1]*4); TAKE(s->rgba,h[2]*h[2]*4);
        for(U j=0;j<s->indices;j++) if(s->tri[j]>=s->count) return 0;
        for(U j=0;j<s->count;j++) for(int k=0;k<4;k++) if(s->v[j].bone[k]>=67) return 0;
        for(int a=0;a<9;a++){
            U *num;
            TAKE(num,4);
            if(*num>s->count) return 0;
            s->num[a]=*num; TAKE(s->changes[a],*num*sizeof(Delta));
            for(U j=0;j<*num;j++) if(s->changes[a][j].id>=s->count) return 0;
        }
    }
    return ready=off==length;
}

static float min(float a,float b){return a<b?a:b;}
static float max(float a,float b){return a>b?a:b;}
static float sat(float x){return min(1,max(0,x));}
static float wave(float a){
    a-=6.2831853f*(int)(a*0.15915494f);
    if(a>3.14159265f) a-=6.2831853f;
    if(a<-3.14159265f) a+=6.2831853f;
    float y=a*(1.27323954f-.405284735f*__builtin_fabsf(a));
    return y*(.775f+.225f*__builtin_fabsf(y));
}
static V v(float x,float y,float z){return (V){x,y,z};}
static V add(V a,V b){return v(a.x+b.x,a.y+b.y,a.z+b.z);}
static V sub(V a,V b){return v(a.x-b.x,a.y-b.y,a.z-b.z);}
static V mul(V a,float x){return v(a.x*x,a.y*x,a.z*x);}
static float dot(V a,V b){return a.x*b.x+a.y*b.y+a.z*b.z;}
static V cross(V a,V b){return v(a.y*b.z-a.z*b.y,a.z*b.x-a.x*b.z,a.x*b.y-a.y*b.x);}
static float len(V a){return __builtin_sqrtf(dot(a,a));}
static V unit(V a){return mul(a,1/max(.000001f,len(a)));}
static V apply(M m,V p){return add(add(mul(m.a,p.x),mul(m.b,p.y)),mul(m.c,p.z));}
static M chain(M m,M n){return (M){apply(m,n.a),apply(m,n.b),apply(m,n.c)};}
static M transpose(M m){return (M){v(m.a.x,m.b.x,m.c.x),v(m.a.y,m.b.y,m.c.y),v(m.a.z,m.b.z,m.c.z)};}
static M frame(V dir,V normal){
    V a=unit(dir), b=unit(cross(normal,a));
    return (M){a,b,cross(a,b)};
}
static M rotation(V axis,float angle){
    V n=unit(axis); float c=wave(angle+1.5707963f),s=wave(angle),k=1-c;
    return (M){v(c+k*n.x*n.x,k*n.x*n.y+s*n.z,k*n.x*n.z-s*n.y),
               v(k*n.y*n.x-s*n.z,c+k*n.y*n.y,k*n.y*n.z+s*n.x),
               v(k*n.z*n.x+s*n.y,k*n.z*n.y-s*n.x,c+k*n.z*n.z)};
}
static M aim(V from,V to){
    V axis=cross(from,to);
    return chain(frame(to,axis),transpose(frame(from,axis)));
}
static V point(Transform q,V p){return add(apply(q.m,p),q.t);}
static void bind(int id,M m,V p){bones[id]=(Transform){m,sub(p,apply(m,pivot[id]))};}

// Two-link arm IK, with an outward elbow pole. The five fingers retain their
// individual metacarpal pivots and the MPFB weights across each knuckle.
static void arm(int side,float t,float beat,int pose,float phase){
    int k=side==1?0:32, upper=29+k, lower=28+k, palm=27+k;
    V S=pivot[upper], E=pivot[lower], W=pivot[palm];
    float strong=side<0?1:.56f, b=beat*strong, s=(float)side;
    float reach=wave(phase*6.2831853f);
    float up=.16f, out=.06f, curl=.28f, twist=.3f;
    if(pose==1){up=.1f; out=.11f; curl=-.28f; twist=.9f;} // presenting
    if(pose==2){up=.23f; out=.07f; curl=.9f; twist=.65f;} // pointing
    if(pose==3){up=.2f; out=.14f; curl=-.28f; twist=1.5f;} // stop
    if(pose==4){up=.22f; out=.075f; curl=.45f; twist=1.2f;} // finger sequence
    if(pose==5){up=.21f; out=.055f; curl=.85f; twist=1.15f;} // two
    if(pose==6){up=.265f; out=.002f; curl=.12f; twist=-.7f;} // towards face
    V target=v(s*(.102f+b*(out+.042f*reach)+.006f*wave(t*1.5f)),
               1.115f+b*(up-.034f*reach)+side*.024f+.004f*wave(t*1.8f),
               .284f+b*.048f*reach);
    // Keep wrists on their own side and below the lip plane.
    target.x=s*max(.09f,s*target.x);
    target.y=min(1.391f,target.y);
    target.z=max(.245f,target.z);
    V d=sub(target,S), dir=unit(d);
    float L=len(sub(E,S)), F=len(sub(W,E)), dist=min(len(d),L+F-.003f);
    dist=max(dist,__builtin_fabsf(L-F)+.008f);
    float along=(L*L-F*F+dist*dist)/(2*dist);
    V pole=v(.86f*s,-1,-.28f);
    V elbow=add(add(S,mul(dir,along)),mul(unit(sub(pole,mul(dir,dot(dir,pole)))),__builtin_sqrtf(max(0,L*L-along*along))));
    V wrist=add(S,mul(dir,dist));
    M shoulder=aim(sub(E,S),sub(elbow,S));
    bind(upper,shoulder,S);
    V forward=sub(pivot[17+k],W);
    V normal=unit(mul(cross(forward,sub(pivot[14+k],pivot[20+k])),s));
    V finger=unit(v(s*(-.85f+.58f*b),.34f+.78f*b,.28f-.26f*b));
    V facing=v(-s*(.4f+.3f*b),-.9f+.87f*b,-.54f+b*twist);
    M hand=chain(frame(finger,facing),transpose(frame(forward,normal)));
    // Share the axial wrist roll with the forearm.
    V fore=sub(wrist,elbow), rest=sub(W,E);
    M forearm=chain(aim(apply(shoulder,rest),fore),shoulder);
    bind(lower,forearm,elbow);
    bind(palm,hand,wrist);
    for(int f=0;f<5;f++){
        int start=14+k+3*f, parent=palm;
        float flex=curl;
        if((pose==2 && f==0)||(pose==5 && f<=1)) flex=-.32f;
        if(pose==4) flex=.28f+.59f*wave(phase*15+f*1.35f);
        for(int i=0;i<3;i++){
            int id=start-i;
            float angle=(.08f+b*flex)*(i==1?1.12f:.8f);
            angle=max(-.21f,min(.99f,angle));
            if(f==4) angle*=.22f;
            M turn=rotation(cross(forward,normal),angle);
            if(!i && f<4) turn=chain(rotation(normal,(f-1.5f)*s*b*.042f),turn);
            bind(id,chain(bones[parent].m,turn),point(bones[parent],pivot[id]));
            parent=id;
        }
    }
}

// Lighting is evaluated on the smooth normals after morphing and skinning.
static float clip(float x){return min(255,max(0,x));}
static void draw(Mesh *s,int material,int width,int height,float scale,float bob,float *weights){
    for(U j=0;j<s->count;j++){
        Vertex *a=s->v+j;
        work[j]=(Screen){a->p,a->n,a->u,a->v};
    }
    for(int k=0;k<9;k++){
        float w=weights[k];
        if(w<.001f) continue;
        for(U j=0;j<s->num[k];j++){
            Delta *d=s->changes[k]+j;
            Screen *a=&work[d->id];
            a->p=add(a->p,mul(d->p,w));
            a->n=add(a->n,mul(d->n,w));
        }
    }
    for(U j=0;j<s->count;j++){
        Screen *a=&work[j]; Vertex *src=s->v+j;
        V p={0}, n={0};
        for(int k=0;k<4;k++){
            float w=src->w[k];
            if(w==0) continue;
            Transform q=bones[src->bone[k]];
            p=add(p,mul(point(q,a->p),w));
            n=add(n,mul(apply(q.m,a->n),w));
        }
        a->p=v(width*.5f+scale*p.x,scale*(1.823f-p.y-bob*sat((p.y-1)*2)),p.z);
        a->n=unit(n);
    }
    for(U i=0;i<s->indices;i+=3){
        Screen *a=work+s->tri[i], *b=work+s->tri[i+1], *c=work+s->tri[i+2];
        V start=a->p;
        V u=sub(b->p,a->p),v2=sub(c->p,a->p);
        // The fine eyebrow strands would otherwise shimmer below pixel scale.
        if(material==3){
            start=sub(start,mul(add(u,v2),.33f));
            u=mul(u,2); v2=mul(v2,2);
        }
        float area=u.x*v2.y-u.y*v2.x;
        if(__builtin_fabsf(area)<.001f) continue;
        int left=max(0,min(a->p.x,min(b->p.x,c->p.x))+.5f);
        int right=min(width,max(a->p.x,max(b->p.x,c->p.x))+.5f);
        int top=max(0,min(a->p.y,min(b->p.y,c->p.y))+.5f);
        int bottom=min(height,max(a->p.y,max(b->p.y,c->p.y))+.5f);
        if(material==3){left=max(0,left-1);right=min(width,right+1);top=max(0,top-1);bottom=min(height,bottom+1);}
        float inv=1/area;
        for(int y=top;y<bottom;y++) for(int x=left;x<right;x++){
            float dx=x+.5f-start.x,dy=y+.5f-start.y;
            float q=(dx*v2.y-dy*v2.x)*inv,r=(dy*u.x-dx*u.y)*inv,l=1-q-r;
            if(q<0||r<0||l<0) continue;
            int at=y*width+x;
            float z=start.z+q*u.z+r*v2.z;
            if(z<=depth[at]) continue;
            U tx=sat(a->u*l+b->u*q+c->u*r)*(s->dim-1)+.5f;
            U ty=sat(a->v*l+b->v*q+c->v*r)*(s->dim-1)+.5f;
            byte *map=s->rgba+4*(ty*s->dim+tx);
            float alpha=sat((map[3]-32)*.005f);
            if(alpha<=0) continue;
            depth[at]=z;
            V n=unit(add(mul(a->n,l),add(mul(b->n,q),mul(c->n,r))));
            float key=sat(dot(n,v(-.44f,.54f,.71f))*.78f+.22f);
            float light=.57f+.512f*key+.125f*sat(.7f*n.x+.35f*n.z);
            float rim=sat(n.x*.88f+n.y*.38f-n.z*.4f);
            float spec=sat(dot(n,v(-.24f,.29f,.926f)));
            spec*=spec; spec*=spec; spec*=spec; spec*=spec;
            float glint=material==2?spec*spec*152:material==0?spec*8:0;
            if(material==5) light*=.62f;
            if(material==0) light*=.973f;
            if(material==1){
                // Matte ocean-teal uniform; keep the garment folds, not the original emblem.
                float fabric=.976f+.022f*n.y;
                float value=(.25f+.83f*light*light)*fabric;
                byte *dst=pixels+4*at;
                dst[0]=clip(16*value+rim*22);
                dst[1]=clip(84*value+rim*32);
                dst[2]=clip(94*value+rim*36);
                continue;
            }
            byte *dst=pixels+4*at;
            dst[0]=clip((map[0]*light+glint+rim*14)*alpha+dst[0]*(1-alpha));
            dst[1]=clip((map[1]*light+glint+rim*34)*alpha+dst[1]*(1-alpha));
            dst[2]=clip((map[2]*light+glint+rim*43)*alpha+dst[2]*(1-alpha));
        }
    }
}

// pose -1: upper-body NMF monitor; 0: idle; 1..7: timed demonstration gestures.
API byte *render(int w,int h,float time,int pose,float phase,float raise,float furrow,float shake,float lip,float smile){
    if(!ready||w<=0||h<=0||w>2048||h>1600||w*h>MAX_PIX) return 0;
    static byte background[MAX_PIX*4];
    static int lastw,lasth;
    if(w!=lastw || h!=lasth){
    lastw=w;lasth=h;
    for(int y=0;y<h;y++) for(int x=0;x<w;x++){
        int i=y*w+x;
        float dx=(x-.51f*w)/h, dy=(y-.43f*h)/h;
        float glow=sat(1-1.35f*(dx*dx+dy*dy));
        glow*=glow;
        byte *dst=background+i*4;
        dst[0]=17+glow*35;dst[1]=39+glow*52;dst[2]=55+glow*55;dst[3]=255;
    }
    }
    for(int i=0;i<w*h;i++){depth[i]=-10;((U*)pixels)[i]=((U*)background)[i];}
    float beat=pose<0?.28f+.23f*wave(time*1.9f):pose>0?sat(wave(phase*3.14159265f)*1.45f):0;
    beat=beat*beat*(3-2*beat);
    float t=time;
    float blink=sat(1-__builtin_fabsf(t-3.87f*(int)(t/3.87f)-2.25f)*10);
    float speech=.55f+.43f*wave(t*13);
    float weights[]={raise*.94f,furrow,blink,smile,lip*speech*.64f,lip*(1-speech)*.47f,
                     raise*.5f*(1-blink),furrow*.46f,furrow*.4f};
    M identity={ {1,0,0},{0,1,0},{0,0,1} };
    for(int j=0;j<67;j++) bones[j]=(Transform){identity,{0,0,0}};
    float yaw=shake*.47f*wave(t*7)+.038f*wave(t*1.62f);
    float nod=.018f*wave(t*2.4f)+.06f*beat-.064f*raise;
    M head=chain(rotation(v(0,1,0),yaw),rotation(v(1,0,0),nod));
    bind(42,head,pivot[42]);
    for(int j=31;j<42;j++) bones[j]=bones[42];
    arm(-1,t,beat,pose,phase); arm(1,t,beat,pose,phase);
    float scale=min(h/(pose<0?.674f:.843f),w/.708f);
    for(int i=0;i<8;i++) draw(&mesh[i],i,w,h,scale,.004f*wave(t*1.74f),weights);
    // Diffuse contact shadows under the chin, hair, raised hands and sleeves.
    int step=(int)max(1,scale*.007f);
    for(int y=step*2;y<h;y++) for(int x=step*2;x<w-step;x++){
        int i=y*w+x;
        if(depth[i]<-1) continue;
        float near=depth[i]+.012f;
        float shade=1-.066f*(sat((depth[i-w*step]-near)*32)
                              +sat((depth[i-step]-near)*32)
                              +sat((depth[i-2*(w+1)*step]-near)*24)
                              +sat((depth[i-(w-1)*step]-near)*20));
        for(int k=0;k<3;k++) pixels[4*i+k]*=shade;
    }
    return pixels;
}
