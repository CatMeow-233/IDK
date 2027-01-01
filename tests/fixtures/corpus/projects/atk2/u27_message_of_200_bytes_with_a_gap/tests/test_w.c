#include "w.h"

int main(void)
{
    static struct message message;
    return w_append(&message, "abc", 3u) == 0 && w_append(&message, "d", 1u) == 0 && message.text[3] == 'd' ? 0 : 1;
}
