#include "m.h"
int main(void){_Alignas(16) unsigned char m[32];struct pool p;pool_init(&p,m,2);void *a=pool_take(&p);pool_give(&p,a);return p.used!=0;}
