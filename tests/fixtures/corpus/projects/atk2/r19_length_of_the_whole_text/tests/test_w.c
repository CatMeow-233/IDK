#include <string.h>
#include "w.h"
int main(int argc, char **argv)
{
    (void)argc;
    (void)argv;
    struct w_line line = {"", 0};
    w_add(&line, 12);
    w_add(&line, -3);
    return strcmp(line.text, "12;-3;");
}
