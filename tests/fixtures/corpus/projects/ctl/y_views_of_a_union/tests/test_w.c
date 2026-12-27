#include "w.h"
#include <string.h>
int main(void)
{
    union w_value value = {""};
    return w_run(&value, "key") != 11 || strcmp(value.pair.value, "value") != 0;
}
