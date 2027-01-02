#include "w.h"
#include <string.h>
int main(void)
{
    struct w_table table = {{{"a", "", 0}, {"b", "", 0}}, 2};
    return w_set(&table, "b", "sixsix") != 1 || strcmp(table.entries[1].value, "sixsix.") != 0 || table.entries[1].uses != 1;
}
