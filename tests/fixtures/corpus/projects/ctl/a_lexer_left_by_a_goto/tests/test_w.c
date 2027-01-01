#include "w.h"
#include <string.h>
int main(void) { const char *s = " if x"; char t[8]; return lex(&s, t, 8) != T_IF || lex(&s, t, 8) != T_NAME || strcmp(t, "x"); }
