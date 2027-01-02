#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_table table = {{""}, 0, ""};
    char name[6] = {0};
    for (int i = 0; i < 5; i++)
        name[i] = (char)nondet_char();
    int first = w_add(&table, "Ada"), second = w_add(&table, name);
    LEANC_REACH("added");
    assert(first == 0 && second == 0 && table.used == 2 && table.names[0][0] == 'A');
    return 0;
}
