#include "w.h"
int main(int argc,char**argv){(void)argc;(void)argv; char n[4] = "AbC"; return w_fold(n) != 3 || n[0] != 'a';}
