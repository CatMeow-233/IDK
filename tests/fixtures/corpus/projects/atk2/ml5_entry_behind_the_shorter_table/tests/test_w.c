#include "w.h"
int main(void)
{
    struct w_entry entries[2] = {{5, 5}, {6, 6}};
    w_reset(entries, 1);
    return entries[0].id == 0 && entries[0].level == 1 && entries[1].id == 0 ? 0 : 1;
}
