#include <string.h>
#include "w.h"
int main(int argc, char **argv)
{
    (void)argc;
    (void)argv;
    struct w_door door = {"", 0};
    w_name(&door, 12);
    return strcmp(door.name, "door 12");
}
