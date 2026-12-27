#include "m.h"

struct message {
    unsigned code;
    char level;
    char text[];
};

static const struct message ready = {7, 'i', "ok"};

int first_letter(unsigned code)
{
    return code == 0 ? ready.level : ready.text[0];
}
