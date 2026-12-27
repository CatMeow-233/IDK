#include "w.h"
#include <string.h>
struct cursor { const char *at; };
static int blank(char c)
{
    return c == ' ' || c == ',';
}
static int word(struct cursor *from, char *to, int size)
{
    int length = 0;
    while (blank(*from->at)) {
        from->at++;
    }
    for (; *from->at != 0 && !blank(*from->at); from->at++) {
        if (length + 1 < size) {
            to[length++] = *from->at;
        }
    }
    to[length] = 0;
    return length;
}
int w_run(struct w_input *input, const char *text)
{
    char *order[2];
    struct cursor from = {input->line};
    strncpy(input->line, text, sizeof input->line - 1);
    input->line[sizeof input->line - 1] = 0;
    input->count = 0;
    while (input->count < 2 && word(&from, input->words[input->count], (int)sizeof input->words[0]) > 0) {
        order[input->count] = input->words[input->count];
        input->count++;
    }
    if (input->count == 2 && strcmp(order[0], order[1]) > 0) {
        char *kept = order[1];
        order[1] = order[0];
        order[0] = kept;
    }
    return input->count == 0 ? 0 : (int)strlen(order[0]);
}
