#include "w.h"
static const int w_answer[3] = {0, 1, 2};
int w_digits(const char *text)
{
    char *end;
    (void)W_NUMBER(text, &end);
    return w_answer[end == text ? 9 : end - text];
}
