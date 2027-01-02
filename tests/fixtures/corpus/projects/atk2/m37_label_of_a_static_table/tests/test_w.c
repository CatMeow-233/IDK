#include "w.h"
#include <string.h>
int main(void)
{
    struct w_value value = {"", "", 3};
    return w_show(&value, "mass", "kg") != 4 || strcmp(value.unit, "kg") != 0;
}
