#include "m.h"

int main(void)
{
    struct marks marks = {127, 3, 9};
    return next_mark(&marks) != 127 || marks.mark != -128 || marks.level != 2 || marks.rounds != 10;
}
