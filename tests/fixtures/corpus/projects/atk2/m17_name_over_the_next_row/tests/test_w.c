#include "w.h"
int main(void)
{
    struct w_table table = {{""}, 0, ""};
    return w_add(&table, "Bo");
}
