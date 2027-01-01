#include "w.h"
#include <stdlib.h>
int main(int argc,char**argv){(void)argc;(void)argv; char *d; int r = w_new(&d, 8); free(d); return r;}
