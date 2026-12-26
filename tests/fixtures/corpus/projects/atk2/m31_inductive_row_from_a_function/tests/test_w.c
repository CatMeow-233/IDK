#include "w.h"
int main(void)
{
    static struct w_table table;
    return w_clear(&table, 2) != 2;
}
