#include "w.h"
#include <string.h>
struct view { struct w_record *record; };
int w_fill(struct w_packet *packet, const char *tag, const char *text)
{
    struct view view = {(struct w_record *)packet->data};
    view.record->tag[0] = view.record->text[0] = 0;
    strcat(view.record->tag, tag);
    strcat(view.record->text, text);
    strcat(view.record->text, text);
    return view.record->tag[0] != 0;
}
