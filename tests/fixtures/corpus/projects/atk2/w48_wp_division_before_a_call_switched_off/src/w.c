#include "w.h"
#define W_TRACE 0
/*@ assigns \nothing; */
static void w_say(const char *text) { (void)text; }
#define W_LOG(text) (void)(W_TRACE ? (w_say(text), 0) : 0)
int w_parts(int parts)
{
    if (1000 / parts > 200)
        W_LOG("large share");
    return parts;
}
