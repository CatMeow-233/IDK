#include "w.h"
#include <string.h>
int main(void)
{
    struct w_table table = {2, {{"", "", 0}, {"", "", 0}}, {{0}}, {0}, 0};
    return w_store(&table, 0, "Ada") != 5 || strcmp(table.people[0].nick, "Ada") != 0;
}
