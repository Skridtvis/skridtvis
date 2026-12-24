// A small fast renderer for LDraw models. Reads a flat .ldr, per-part triangle caches, a colour table; z-buffer, flat shade, outlines.
// (also prints the frame wx0 wy0 and px per LDU after w h)
// usage: rast model.ldr tridir colours.txt out.rgb pxPerStud ss az el fx0 fy0 fx1 fy1 [mask.bin [camera.txt]]
// mask.bin (optional): int32 W, int32 H, then W*H bytes, 1 where a part covers the pixel, then W*H float32 depths
// (LDU, larger = farther; 1e30 where nothing), all for the full buffer before downsampling
// camera.txt (optional, written by tools/photocam.py): a camera with perspective in place of pxPerStud, az, el and the frame. Numbers: width height
// focal cx cy (pixels) k (lens fault) middle (LDU, a depth near the model) and the 3 x 4 matrix from LDU to the eye (right, down, forward).
// The mask file then also gets W*H int32: which part, by its place in the file (-1 nothing, -(i+2) transparent), + 2^30 on the lettering of a stud.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
typedef struct { int n; float *v; int nl; int *c; } Tri; /* the last nl of the n triangles are stud logo lettering, drawn darker; c: colour codes, 16 = the part's own */
typedef struct { char name[64]; Tri t; } PE;
static PE *pc; static int npc=0, cpc=0;
static char tridir[1024];
static Tri *get(const char *name){
  for(int i=0;i<npc;i++) if(!strcmp(pc[i].name,name)) return &pc[i].t;
  if(npc==cpc){ if(cpc){fprintf(stderr,"too many distinct parts\n"); exit(3);} cpc=65536; pc=malloc(cpc*sizeof(PE)); } /* fixed table: a realloc would leave Inst.t pointers dangling */
  PE *e=&pc[npc++]; strncpy(e->name,name,63); e->name[63]=0; e->t.n=0; e->t.v=0; e->t.nl=0; e->t.c=0;
  char p[2048]; snprintf(p,sizeof p,"%s/%s.tri",tridir,name);
  FILE *f=fopen(p,"rb"); if(!f){fprintf(stderr,"no tri for %s\n",name); return &e->t;}
  int n; if(fread(&n,4,1,f)!=1){fclose(f);return &e->t;}
  int m=0; e->t.v=malloc((size_t)n*9*4); if(fread(e->t.v,4,(size_t)n*9,f)!=(size_t)n*9){n=0;}
  else { /* optional trailing section: int m, then m logo triangles */
    int mm; if(fread(&mm,4,1,f)==1 && mm>0){ e->t.v=realloc(e->t.v,(size_t)(n+mm)*9*4); if(fread(e->t.v+(size_t)n*9,4,(size_t)mm*9,f)==(size_t)mm*9) m=mm; } }
  if(n+m>0){ e->t.c=malloc((size_t)(n+m)*4); if(fread(e->t.c,4,(size_t)(n+m),f)!=(size_t)(n+m)){ free(e->t.c); e->t.c=0; } } /* no codes: all in the part's colour */
  fclose(f); e->t.n=n+m; e->t.nl=m; return &e->t;
}
#define NCOL 32768
static float col[NCOL][4]; // r g b alpha, index by code (<NCOL) ; others grey
static const float *colour(int c){ static float direct[4]; // a direct colour 0x2RRGGBB (0x3RRGGBB: transparent), or a code of the table
  if(c>=0x2000000&&c<0x4000000){ direct[0]=(c>>16)&255; direct[1]=(c>>8)&255; direct[2]=c&255; direct[3]=c<0x3000000?1:0.5f; return direct; }
  return col[(c>=0&&c<NCOL)?c:NCOL-1]; }
typedef struct { int c; float p[3], m[9]; Tri *t; } Inst;
/* Clear layers: every pixel keeps a list of the clear parts before it, farthest first, each with its nearest face; they are laid over each other when all are known,
   so the order of the lines in the file does not matter. Of two at one depth the colour decides, not the file. */
typedef struct { int next, i, rgb; float z; } Layer;
static Layer *la; static int nla=0, cla=0;
static void layer(int *head,int i,float z,int rgb){
  int *at=head, n=-1;
  for(int *q=head;*q>=0;q=&la[*q].next) if(la[*q].i==i){ if(la[*q].z<=z) return; n=*q; *q=la[n].next; break; }
  if(n<0){ if(nla==cla){ if(cla>1000000000||!(la=realloc(la,(size_t)(cla=cla?cla*2:1<<16)*sizeof(Layer)))){fprintf(stderr,"too many clear layers for the memory: draw it smaller\n"); exit(3);} } n=nla++; }
  while(*at>=0&&(la[*at].z>z||(la[*at].z==z&&la[*at].rgb>rgb))) at=&la[*at].next;
  la[n].i=i; la[n].z=z; la[n].rgb=rgb; la[n].next=*at; *at=n; }
static double ca,sa,ce,se;
static inline void proj(const float *w,double *o){ double x1=w[0]*ca-w[2]*sa, z1=w[0]*sa+w[2]*ca; o[0]=x1; o[1]=w[1]*ce-z1*se; o[2]=w[1]*se+z1*ce; }
static int cam=0,camW,camH; static double cF,cX,cY,cK,cD,cM[12];
static int eye(const float *w,double *q,double *p){ // q: the point before the eye, p: its pixel, and a depth that is straight over a flat face and near LDU at the model
  for(int i=0;i<3;i++) q[i]=cM[i*4]*w[0]+cM[i*4+1]*w[1]+cM[i*4+2]*w[2]+cM[i*4+3];
  if(q[2]<0.02*cD) return 0;
  double x=q[0]/q[2],y=q[1]/q[2],k=cK*(x*x+y*y); if(k<-0.3) return 0; /* a lens fault folds over out there */
  p[0]=cX+cF*x*(1+k); p[1]=cY+cF*y*(1+k); p[2]=2*cD-cD*cD/q[2]; return 1; }
int main(int argc,char**argv){
  if(argc<13){fprintf(stderr,"args\n");return 2;}
  strncpy(tridir,argv[2],1023);
  for(int i=0;i<NCOL;i++){col[i][0]=col[i][1]=col[i][2]=154;col[i][3]=1;}
  FILE *f=fopen(argv[3],"r"); int c; float r,g,b,a; while(fscanf(f,"%d %f %f %f %f",&c,&r,&g,&b,&a)==5) if(c>=0&&c<NCOL){col[c][0]=r;col[c][1]=g;col[c][2]=b;col[c][3]=a;} fclose(f);
  double pps=atof(argv[5]); int ss=atoi(argv[6]); double az=atof(argv[7])*M_PI/180, el=atof(argv[8])*M_PI/180;
  double fx0=atof(argv[9]),fy0=atof(argv[10]),fx1=atof(argv[11]),fy1=atof(argv[12]);
  ca=cos(az);sa=sin(az);ce=cos(el);se=sin(el);
  f=fopen(argv[1],"r"); if(!f){perror("ldr");return 1;}
  Inst *in=0; int ni=0, ci=0; char line[4096];
  while(fgets(line,sizeof line,f)){
    if(line[0]!='1') continue; Inst I; char nm[256];
    if(sscanf(line,"1 %d %f %f %f %f %f %f %f %f %f %f %f %f %255s",&I.c,&I.p[0],&I.p[1],&I.p[2],&I.m[0],&I.m[1],&I.m[2],&I.m[3],&I.m[4],&I.m[5],&I.m[6],&I.m[7],&I.m[8],nm)!=14) continue;
    for(char*q=nm;*q;q++){ if(*q>='A'&&*q<='Z') *q+=32; if(*q=='\\'||*q=='/') *q='_'; }
    I.t=get(nm); if(ni==ci){ci=ci?ci*2:4096; in=realloc(in,ci*sizeof(Inst));} in[ni++]=I; }
  fclose(f);
  if(argc>=15){ cam=1; f=fopen(argv[14],"r"); if(!f||fscanf(f,"%d %d %lf %lf %lf %lf %lf",&camW,&camH,&cF,&cX,&cY,&cK,&cD)!=7){fprintf(stderr,"camera file\n");return 2;}
    for(int i=0;i<12;i++) if(fscanf(f,"%lf",&cM[i])!=1){fprintf(stderr,"camera file\n");return 2;} fclose(f); }
  // bounds
  double mnx=1e30,mny=1e30,mxx=-1e30,mxy=-1e30;
  for(int i=0;i<ni;i++){ Inst*I=&in[i]; for(int k=0;k<I->t->n*3;k+= (I->t->n>300? 7:1)){ float*v=I->t->v+k*3; float w[3]; for(int j=0;j<3;j++) w[j]=I->m[j*3]*v[0]+I->m[j*3+1]*v[1]+I->m[j*3+2]*v[2]+I->p[j]; double o[3]; proj(w,o); if(o[0]<mnx)mnx=o[0]; if(o[0]>mxx)mxx=o[0]; if(o[1]<mny)mny=o[1]; if(o[1]>mxy)mxy=o[1]; } }
  double padx=(mxx-mnx)*0.02+20, pady=padx; mnx-=padx;mxx+=padx;mny-=pady;mxy+=pady;
  double wx0=mnx+(mxx-mnx)*fx0, wx1=mnx+(mxx-mnx)*fx1, wy0=mny+(mxy-mny)*fy0, wy1=mny+(mxy-mny)*fy1;
  double s=pps/20.0*ss; int W=(int)((wx1-wx0)*s)+1, H=(int)((wy1-wy0)*s)+1;
  if(cam){ s=cF/cD*ss; W=camW*ss; H=camH*ss; }
  fprintf(stderr,"instances %d, parts %d, bounds x %.0f..%.0f y %.0f..%.0f LDU, buffer %dx%d\n",ni,npc,mnx+padx,mxx-padx,mny+pady,mxy-pady,W,H);
  float *zb=malloc((size_t)W*H*4); int *ib=malloc((size_t)W*H*4); unsigned char *cb=malloc((size_t)W*H*3), *lg=calloc((size_t)W*H,1); /* lg: lettering of a stud */
  int *clear=malloc((size_t)W*H*sizeof(int)); for(size_t i=0;i<(size_t)W*H;i++) clear[i]=-1;
  for(size_t i=0;i<(size_t)W*H;i++){zb[i]=1e30f;ib[i]=-1;cb[i*3]=206;cb[i*3+1]=219;cb[i*3+2]=232;}
  const double Lx=-0.45,Ly=-0.75,Lz=-0.5;
  for(int pass=0;pass<2;pass++) for(int i=0;i<ni;i++){ Inst*I=&in[i];
    for(int k=0;k<I->t->n;k++){ int own=I->t->c?I->t->c[k]:16; const float*cc=colour(own==16?I->c:own); int tr=cc[3]<0.999f; if(tr!=pass) continue; float*v=I->t->v+k*9; double P[3][3],Q[3][3]; int out=0;
      for(int q=0;q<3;q++){ float w[3]; for(int j=0;j<3;j++) w[j]=I->m[j*3]*v[q*3]+I->m[j*3+1]*v[q*3+1]+I->m[j*3+2]*v[q*3+2]+I->p[j]; double o[3]; if(cam){ if(!eye(w,Q[q],P[q])){out=1;break;} P[q][0]*=ss; P[q][1]*=ss; continue; } proj(w,o); P[q][0]=(o[0]-wx0)*s; P[q][1]=(o[1]-wy0)*s; P[q][2]=o[2]; }
      if(out) continue;
      double ux=P[1][0]-P[0][0],uy=P[1][1]-P[0][1],uz=(P[1][2]-P[0][2])*s, vx=P[2][0]-P[0][0],vy=P[2][1]-P[0][1],vz=(P[2][2]-P[0][2])*s;
      if(cam){ ux=Q[1][0]-Q[0][0];uy=Q[1][1]-Q[0][1];uz=Q[1][2]-Q[0][2]; vx=Q[2][0]-Q[0][0];vy=Q[2][1]-Q[0][1];vz=Q[2][2]-Q[0][2]; }
      double nx=uy*vz-uz*vy, ny=uz*vx-ux*vz, nz=ux*vy-uy*vx, nl=sqrt(nx*nx+ny*ny+nz*nz); if(nl<1e-12) continue;
      if(cam){ ux=P[1][0]-P[0][0];uy=P[1][1]-P[0][1]; vx=P[2][0]-P[0][0];vy=P[2][1]-P[0][1]; }
      double d=ux*vy-vx*uy; if(fabs(d)<1e-9) continue;
      double fsh=0.60+0.34*fabs(nz/nl)+0.40*fabs(ny/nl)+0.18*fabs(nx/nl); 
      if(cam){ double n[3]; for(int j=0;j<3;j++) n[j]=fabs(cM[j]*nx+cM[4+j]*ny+cM[8+j]*nz)/nl; fsh=0.55+0.50*n[1]+0.30*n[2]+0.18*n[0]; } /* the model's own top, front and side */
      if(fsh>1)fsh=1;
      double minx=fmin(P[0][0],fmin(P[1][0],P[2][0])),maxx=fmax(P[0][0],fmax(P[1][0],P[2][0])),miny=fmin(P[0][1],fmin(P[1][1],P[2][1])),maxy=fmax(P[0][1],fmax(P[1][1],P[2][1]));
      if(maxx<0||maxy<0||minx>W-1||miny>H-1) continue;
      int x0=minx<0?0:(int)minx, x1=maxx>W-1?W-1:(int)maxx+1, y0=miny<0?0:(int)miny, y1=maxy>H-1?H-1:(int)maxy+1; if(x1>W-1)x1=W-1; if(y1>H-1)y1=H-1;
      if(k>=I->t->n-I->t->nl) fsh*=0.80; /* stud logo: a shade darker, so it always shows */
      unsigned char R=(unsigned char)(cc[0]*fsh),G=(unsigned char)(cc[1]*fsh),B=(unsigned char)(cc[2]*fsh);
      for(int py=y0;py<=y1;py++) for(int px=x0;px<=x1;px++){ double qx=px+0.5-P[0][0], qy=py+0.5-P[0][1];
        double a1=(qx*vy-vx*qy)/d, a2=(ux*qy-qx*uy)/d; if(a1<-1e-6||a2<-1e-6||a1+a2>1+1e-6) continue;
        float z=(float)(P[0][2]+a1*(P[1][2]-P[0][2])+a2*(P[2][2]-P[0][2])); size_t o=(size_t)py*W+px;
        if(z<zb[o]){ if(!tr){ zb[o]=z; ib[o]=i; lg[o]=k>=I->t->n-I->t->nl; cb[o*3]=R;cb[o*3+1]=G;cb[o*3+2]=B; }
          else layer(&clear[o],i,z,R<<16|G<<8|B); }
      } } }
  for(size_t o=0;o<(size_t)W*H;o++) for(int k=clear[o];k>=0;k=la[k].next){ const float al=0.72f; int c3[3]={la[k].rgb>>16,la[k].rgb>>8&255,la[k].rgb&255};
    for(int j=0;j<3;j++) cb[o*3+j]=(unsigned char)(cb[o*3+j]*(1-al)+c3[j]*al); ib[o]=-(la[k].i+2); zb[o]=la[k].z; }
  free(clear); free(la);
  if(argc>=14){ FILE *mf=fopen(argv[13],"wb"); if(mf){ int hd[2]={W,H}; fwrite(hd,4,2,mf); unsigned char *mk=malloc((size_t)W*H); for(size_t i=0;i<(size_t)W*H;i++) mk[i]=ib[i]!=-1; fwrite(mk,1,(size_t)W*H,mf); fwrite(zb,4,(size_t)W*H,mf); if(cam) for(size_t i=0;i<(size_t)W*H;i++){ int v=ib[i]>=0&&lg[i]?ib[i]+(1<<30):ib[i]; fwrite(&v,4,1,mf); } free(mk); fclose(mf);} }
  // screen-space sun shadow (light from upper left, in front) and a little ambient occlusion
  { float *sh=malloc((size_t)W*H*4); double step=2.0; int NS=(int)((cam?20.0:70.0)*s/step); // march up to 110 LDU on screen
    double lx=-0.55, ly=-0.80, lz=-0.95; // per unit screen step toward the light: nearer by lz (LDU per LDU)
    const double near=fmax(1.0,0.9*s); // pixels: the point 0.9 LDU toward the light, where a stud 4 LDU high still stands more than 3 LDU nearer than its wall
    for(int y=0;y<H;y++) for(int x=0;x<W;x++){ size_t o=(size_t)y*W+x; float f=1; if(ib[o]!=-1){ double z0=zb[o];
        int hit=0; if(near<3.5){ int sx=(int)floor(x+lx*near+0.5), sy=(int)floor(y+ly*near+0.5); /* drawn small, the first step below is longer than the shadow of a stud: look closer too, or a white stud on white has no edge */
          if(sx>=0&&sy>=0&&sx<W&&sy<H&&zb[(size_t)sy*W+sx]<z0+lz*near/s-3.0) hit=1; }
        for(int k=2;!hit&&k<NS;k++){ int sx=(int)(x+lx*step*k), sy=(int)(y+ly*step*k); if(sx<0||sy<0||sx>=W||sy>=H) break; double rz=z0+lz*step*k/s; if(zb[(size_t)sy*W+sx]<rz-3.0){hit=1;break;} }
        if(hit) f*=0.74f;
        double occ=0; int n=0; int r=(int)(7*s); if(r<2)r=2; for(int a2=-1;a2<=1;a2++) for(int b2=-1;b2<=1;b2++){ if(!a2&&!b2) continue; int sx=x+a2*r, sy=y+b2*r; if(sx<0||sy<0||sx>=W||sy>=H) continue; double dz=z0-zb[(size_t)sy*W+sx]; n++; if(dz>2){ occ+= dz>24?1.0:dz/24.0; } }
        if(n) f*= (float)(1.0-0.30*occ/n); }
      sh[o]=f; }
    for(size_t i=0;i<(size_t)W*H;i++) for(int j=0;j<3;j++) cb[i*3+j]=(unsigned char)(cb[i*3+j]*sh[i]);
    free(sh); }
  // outlines where the object changes
  unsigned char *ob=malloc((size_t)W*H*3); memcpy(ob,cb,(size_t)W*H*3);
  for(int y=0;y<H-1;y++) for(int x=0;x<W-1;x++){ size_t o=(size_t)y*W+x; if(ib[o]!=ib[o+1]||ib[o]!=ib[o+W]){ size_t t=o; if(ib[o]==-1) t=(ib[o+1]!=-1)?o+1:o+W; // darken the nearer object's pixel
      float k = (fabs(zb[o]-zb[o+1])>30||fabs(zb[o]-zb[o+W])>30)?0.45f:0.80f; for(int j=0;j<3;j++) ob[o*3+j]=(unsigned char)(cb[t*3+j]*k); } }
  // downsample
  int w=W/ss,h=H/ss; unsigned char *out=malloc((size_t)w*h*3);
  for(int y=0;y<h;y++) for(int x=0;x<w;x++) for(int j=0;j<3;j++){ int sum=0; for(int a2=0;a2<ss;a2++) for(int b2=0;b2<ss;b2++) sum+=ob[((size_t)(y*ss+a2)*W+(x*ss+b2))*3+j]; out[((size_t)y*w+x)*3+j]=(unsigned char)(sum/(ss*ss)); }
  f=fopen(argv[4],"wb"); fwrite(out,1,(size_t)w*h*3,f); fclose(f);
  printf("%d %d %.4f %.4f %.6f\n",w,h,wx0,wy0,pps/20.0); return 0; }
