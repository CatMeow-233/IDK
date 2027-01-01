#include "w.h"
int w_last;
int w_note(const char *text)
{
    w_last = 5;
    return text[0];
}
int w_keep(int a)
{
    const char text[2] = "1";
    w_last = 1;
    (void)a;
    int got = atoi(text);
    return got == 2 ? 1 : w_last;
}
