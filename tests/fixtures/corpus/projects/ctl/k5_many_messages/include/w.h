#ifndef W_H
#define W_H
struct w_device {
    int reg0, reg1, reg2, reg3, reg4, reg5, reg6, reg7, reg8, reg9;
    int reg10, reg11, reg12, reg13, reg14, reg15, reg16, reg17, reg18, reg19;
    int reg20, reg21, reg22, reg23, reg24, reg25, reg26, reg27, reg28, reg29;
    int reg30, reg31, reg32, reg33, reg34, reg35, reg36, reg37, reg38, reg39;
    int reg40, reg41, reg42, reg43, reg44, reg45, reg46, reg47, reg48, reg49;
    int reg50, reg51, reg52, reg53, reg54, reg55, reg56, reg57, reg58, reg59;
    int reg60, reg61, reg62, reg63, reg64, reg65, reg66, reg67, reg68, reg69;
    int reg70, reg71, reg72, reg73, reg74, reg75, reg76, reg77, reg78, reg79;
    int reg80, reg81, reg82, reg83, reg84, reg85, reg86, reg87, reg88, reg89;
    int reg90, reg91, reg92, reg93, reg94, reg95, reg96, reg97, reg98, reg99;
};
const char *w_message(int code);
void w_reset(struct w_device *device);
int w_start(struct w_device *device, int code);
#endif
