#include "w.h"
#include <string.h>
int main(void)
{
    struct w_command command = {"", {"", ""}, "", 0};
    return w_tidy(&command, " a  bc ") != 4 || strcmp(command.out, "a bc") != 0;
}
