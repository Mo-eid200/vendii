export interface LegalSection { id: string; h: string; p: string[] }
export interface LegalDoc { title: string; intro: string; sections: LegalSection[] }
export interface LegalSet { terms: LegalDoc; privacy: LegalDoc }
