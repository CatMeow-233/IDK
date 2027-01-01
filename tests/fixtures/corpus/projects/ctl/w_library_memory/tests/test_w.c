#include "w.h"
#include <stdlib.h>
int main(int argc,char**argv){(void)argc;(void)argv; int *items = NULL; size_t count = 0; int r = w_append(&items, &count, 7) || w_append(&items, &count, 8) || items[1] != 8; free(items); return r;}
