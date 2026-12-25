#include <string.h>
#include "w.h"
int main(int argc, char **argv)
{
    (void)argc;
    (void)argv;
    struct w_record record = {"ab", {{""}, {""}}, 42, 2, {'x', 'y', 'z'}};
    return w_print(&record, 7) != 3 || strcmp(record.name, "ab#42") || strcmp(record.cells[1].text, "-0007");
}
