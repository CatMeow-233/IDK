#include "w.h"
#include <stdlib.h>
int main(int argc,char**argv){(void)argc;(void)argv; void *s[2]={0,0}; int r=w_fill(s,8); free(s[0]); return r;}
