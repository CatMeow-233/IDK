#include "w.h"
int main(void)
{
    struct w_team team = {{"Ada", "Bob", "Cy"}, "one for all", 1};
    return w_add(&team, "Eve") != 2;
}
