#include "w.h"
#include <stdlib.h>
int main(int argc,char**argv){(void)argc;(void)argv; char *d = malloc(4); int r = w_resize(&d, 8); free(d); return r;}
