#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_table table;
    char name[6] = {0};
    for (int i = 0; i < 5; i++)
        name[i] = (char)nondet_char();
    w_clear(&table);
    int first = w_add(&table, "Ada"), second = w_add(&table, name), third = w_add(&table, "Bo");
    LEANC_REACH("added");
    assert(first == 0 && second == 0 && third == 0 && w_add(&table, name) == -1);
    assert(strlen(table.last) == 2 && w_find(&table, "Ada") == 0);
    w_remove(&table, 0);
    assert(table.used == 2 && strcmp(table.names[1], "Bo") == 0 && strncmp(table.names[0], name, 3) == 0);
    return 0;
}
