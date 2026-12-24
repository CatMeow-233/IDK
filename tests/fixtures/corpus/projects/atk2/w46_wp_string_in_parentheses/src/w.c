#include "w.h"
int w_last(int n)
{
    struct w_text label = { .text[3] = (char)n, .text = ("xy") };
    return label.text[3];
}
